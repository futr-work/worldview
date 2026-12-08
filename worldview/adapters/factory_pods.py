"""Read-only adapter for Factory Pods (pod.toml + wrangler.jsonc) and Factory Hub policy."""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from pathlib import Path
from typing import Any

from worldview.model import (
    AdapterBatch,
    Conduit,
    Entity,
    EvidenceHandle,
    SourceCoverage,
    ValidationError,
    qualify_id,
    utc_now_iso,
)

ADAPTER = "factory-mesh"
SOURCE = "factory-pods"
WS_ADAPTER = "workspaces"
HUB_ENTITY_ID = qualify_id(ADAPTER, "pod", "factory-hub")

_JSONC_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_JSONC_LINE_COMMENT_RE = re.compile(r"(^|\s)//.*$", re.MULTILINE)
_JSONC_TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")


def _parse_jsonc(raw_text: str) -> Any:
    no_block = _JSONC_BLOCK_COMMENT_RE.sub("", raw_text)
    no_line = _JSONC_LINE_COMMENT_RE.sub(r"\1", no_block)
    clean = _JSONC_TRAILING_COMMA_RE.sub(r"\1", no_line)
    return json.loads(clean)


def _safe_str(val: Any, max_len: int = 128) -> str | None:
    if not isinstance(val, str):
        return None
    cleaned = " ".join(val.split())
    return cleaned[:max_len] if cleaned else None


def collect_factory_pods(
    factory_pods_root: Path,
    *,
    factory_hub_root: Path | None = None,
    registered_workspaces: set[str],
    observed_at: str | None = None,
) -> AdapterBatch:
    """Read local Factory Pod manifests, Wrangler service bindings, and Factory Hub admitted repos."""
    now = observed_at or utc_now_iso()
    pods_dir = factory_pods_root / "pods"
    if not pods_dir.exists() and (factory_hub_root is None or not factory_hub_root.exists()):
        cov = SourceCoverage(
            source=SOURCE,
            status="unavailable",
            observed_at=now,
            record_count=None,
            error_count=1,
            gaps=["factory-pods/pods directory not found"],
        )
        return AdapterBatch(source=SOURCE, coverage=cov)

    entities: list[Entity] = []
    conduits: list[Conduit] = []
    discovered_pod_ids: set[str] = set()
    pending_bindings: list[tuple[str, str, str, list[EvidenceHandle]]] = []
    errors = 0
    pod_count = 0

    # 1. Factory Hub central control room (if present)
    if factory_hub_root is not None and factory_hub_root.exists():
        policy_path = factory_hub_root / "factory-policy.json"
        admitted_repos: list[str] = []
        policy_sha: str | None = None
        if policy_path.exists():
            try:
                raw_policy = policy_path.read_bytes()
                policy_sha = hashlib.sha256(raw_policy).hexdigest()
                policy_data = json.loads(raw_policy.decode("utf-8"))
                raw_repos = policy_data.get("admittedRepositories") if isinstance(policy_data, dict) else []
                if isinstance(raw_repos, list):
                    admitted_repos = [str(r).strip() for r in raw_repos if isinstance(r, str) and r.strip()][:32]
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                errors += 1

        hub_ev = [
            EvidenceHandle(
                source=SOURCE,
                locator="factory-hub/factory-policy.json" if policy_sha else "factory-hub",
                observed_at=now,
                content_sha256=policy_sha,
            )
        ]
        entities.append(
            Entity(
                id=HUB_ENTITY_ID,
                adapter=ADAPTER,
                kind="factory_pod",
                native_id="factory-hub",
                label="factory-hub",
                status="configured",
                provenance="configured",
                attrs={
                    "role": "central-hub-mesh",
                    "runtime": "cloudflare-worker",
                    "admitted_repo_count": len(admitted_repos),
                    "admitted_repos": admitted_repos[:16],
                },
                evidence=hub_ev,
            )
        )
        discovered_pod_ids.add("factory-hub")
        pod_count += 1

        # Link Factory Hub admitted repositories to registered workspaces when names match.
        ws_lower_map = {w.lower(): w for w in registered_workspaces}
        for repo_full in admitted_repos:
            repo_short = repo_full.split("/")[-1].strip()
            matched_ws = ws_lower_map.get(repo_short.lower())
            target_ws = matched_ws or repo_short
            target_qid = qualify_id(WS_ADAPTER, "workspace", target_ws)
            conduits.append(
                Conduit(
                    id=f"{ADAPTER}:admits:{target_ws}",
                    adapter=ADAPTER,
                    relation="admits_repository",
                    lens="governance",
                    source_id=HUB_ENTITY_ID,
                    target_id=target_qid,
                    provenance="configured",
                    resolution="resolved" if matched_ws else "unresolved",
                    attrs={"repo": repo_full},
                    evidence=hub_ev,
                )
            )

    # 2. Individual Factory Pods under factory-pods/pods/*/pod.toml
    if pods_dir.exists():
        for pod_dir in sorted(p for p in pods_dir.iterdir() if p.is_dir()):
            toml_path = pod_dir / "pod.toml"
            if not toml_path.exists():
                continue
            try:
                raw_toml = toml_path.read_bytes()
                toml_sha = hashlib.sha256(raw_toml).hexdigest()
                parsed_toml = tomllib.loads(raw_toml.decode("utf-8"))
            except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
                errors += 1
                continue

            pod_sec = parsed_toml.get("pod") if isinstance(parsed_toml.get("pod"), dict) else {}
            harness_sec = parsed_toml.get("harness") if isinstance(parsed_toml.get("harness"), dict) else {}
            tools_sec = parsed_toml.get("tools") if isinstance(parsed_toml.get("tools"), dict) else {}

            pod_name = _safe_str(pod_sec.get("name"), 64) or pod_dir.name
            role = _safe_str(pod_sec.get("role"), 64) or "worker"
            version = _safe_str(pod_sec.get("version"), 32)
            runtime = _safe_str(harness_sec.get("runtime"), 48) or "unknown"
            engine = _safe_str(harness_sec.get("engine"), 48) or "unknown"
            mcp_tools = [
                str(t).strip()[:64]
                for t in (tools_sec.get("mcp") or [])
                if isinstance(t, str) and t.strip()
            ][:24]

            evidence = [
                EvidenceHandle(
                    source=SOURCE,
                    locator=f"factory-pods/pods/{pod_dir.name}/pod.toml",
                    observed_at=now,
                    content_sha256=toml_sha,
                )
            ]

            attrs: dict[str, Any] = {
                "template": pod_dir.name,
                "role": role,
                "runtime": runtime,
                "engine": engine,
                "mcp_tool_count": len(mcp_tools),
                "mcp_tools": mcp_tools[:24],
                "live_heartbeat": "unavailable",
            }

            # Optional wrangler.jsonc for D1 database names, crons, and service-to-service bindings
            wrangler_path = pod_dir / "wrangler.jsonc"
            if wrangler_path.exists():
                try:
                    raw_w = wrangler_path.read_bytes()
                    w_sha = hashlib.sha256(raw_w).hexdigest()
                    w_data = _parse_jsonc(raw_w.decode("utf-8"))
                    if isinstance(w_data, dict):
                        evidence.append(
                            EvidenceHandle(
                                source=SOURCE,
                                locator=f"factory-pods/pods/{pod_dir.name}/wrangler.jsonc",
                                observed_at=now,
                                content_sha256=w_sha,
                            )
                        )
                        d1_list = w_data.get("d1_databases")
                        if isinstance(d1_list, list) and d1_list:
                            db_names = [
                                _safe_str(d.get("database_name"), 64)
                                for d in d1_list
                                if isinstance(d, dict) and _safe_str(d.get("database_name"), 64)
                            ]
                            if db_names:
                                attrs["d1_databases"] = db_names[:4]
                        triggers = w_data.get("triggers")
                        if isinstance(triggers, dict) and isinstance(triggers.get("crons"), list):
                            attrs["crons"] = [str(c)[:32] for c in triggers["crons"][:4]]
                        services = w_data.get("services")
                        if isinstance(services, list):
                            for svc in services[:20]:
                                if isinstance(svc, dict):
                                    svc_name = _safe_str(svc.get("service"), 64)
                                    binding_name = _safe_str(svc.get("binding"), 48) or "service"
                                    if svc_name:
                                        pending_bindings.append((pod_name, svc_name, binding_name, evidence))
                        worker_loaders = w_data.get("worker_loaders")
                        if isinstance(worker_loaders, list) and worker_loaders:
                            loader_bindings = [
                                _safe_str(wl.get("binding"), 48)
                                for wl in worker_loaders[:8]
                                if isinstance(wl, dict) and _safe_str(wl.get("binding"), 48)
                            ]
                            attrs["code_mode"] = True
                            if loader_bindings:
                                attrs["worker_loaders"] = loader_bindings
                except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                    errors += 1

            try:
                pod_qid = qualify_id(ADAPTER, "pod", pod_name)
                entities.append(
                    Entity(
                        id=pod_qid,
                        adapter=ADAPTER,
                        kind="factory_pod",
                        native_id=pod_name,
                        label=pod_name,
                        version=version,
                        status="configured",
                        provenance="configured",
                        attrs=attrs,
                        evidence=evidence,
                    )
                )
                discovered_pod_ids.add(pod_name)
                pod_count += 1

                # Link pod to matching registered workspace if present (e.g., starter, measurement)
                if pod_name in registered_workspaces:
                    conduits.append(
                        Conduit(
                            id=f"{ADAPTER}:workspace:{pod_name}",
                            adapter=ADAPTER,
                            relation="defined_in_workspace",
                            lens="containment",
                            source_id=pod_qid,
                            target_id=qualify_id(WS_ADAPTER, "workspace", pod_name),
                            provenance="configured",
                            resolution="resolved",
                            evidence=evidence,
                        )
                    )
            except ValidationError:
                errors += 1

    # Emit service-to-service bindings between pods (marking external/unseen pods as unresolved)
    for src_pod, dst_svc, binding_name, ev in pending_bindings:
        try:
            src_qid = qualify_id(ADAPTER, "pod", src_pod)
            dst_qid = qualify_id(ADAPTER, "pod", dst_svc)
            conduits.append(
                Conduit(
                    id=f"{ADAPTER}:binds:{src_pod}->{dst_svc}",
                    adapter=ADAPTER,
                    relation="binds_service",
                    lens="dependency",
                    source_id=src_qid,
                    target_id=dst_qid,
                    provenance="configured",
                    resolution="resolved" if dst_svc in discovered_pod_ids else "unresolved",
                    attrs={"binding": binding_name},
                    evidence=ev,
                )
            )
        except ValidationError:
            errors += 1

    cov = SourceCoverage(
        source=SOURCE,
        status="ok" if errors == 0 and pod_count > 0 else ("degraded" if pod_count > 0 else "unavailable"),
        observed_at=now,
        record_count=pod_count,
        error_count=errors,
        unavailable_metrics=["live_pod_heartbeats", "hub_queue_depth"],
        note="Static Factory Pod manifests & Wrangler bindings; live edge heartbeats require authenticated Factory Hub poll",
    )
    return AdapterBatch(source=SOURCE, coverage=cov, entities=entities, conduits=conduits)
