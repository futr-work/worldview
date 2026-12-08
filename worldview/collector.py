"""Coordinated read-only collector wiring adapters, deterministic layout, and history."""

from __future__ import annotations

import os
from pathlib import Path

from worldview.adapters.factory_pods import collect_factory_pods
from worldview.adapters.gates import collect_governance_gates
from worldview.adapters.hub_sessions import collect_hub_sessions
from worldview.adapters.runs import RunsAdapter
from worldview.adapters.servers import collect_servers
from worldview.adapters.sidecar import collect_sidecar_health
from worldview.adapters.system_scan import collect_system_scan
from worldview.adapters.workspaces import collect_workspaces
from worldview.demo import collect_demo_batches
from worldview.history import ProjectionStore
from worldview.layout import LayoutAllocator
from worldview.model import utc_now_iso


def resolve_default_operator_root() -> Path:
    env_root = os.environ.get("WORLDVIEW_OPERATOR_ROOT")
    if env_root:
        return Path(env_root).expanduser().resolve()
    return Path.home() / ".config" / "worldview"


def resolve_default_runtime_root() -> Path:
    env_rt = os.environ.get("WORLDVIEW_RUNTIME_ROOT")
    if env_rt:
        return Path(env_rt).expanduser()
    return Path.home() / ".local" / "share" / "worldview"


def resolve_default_state_dir(*, demo: bool = False) -> Path:
    env_state = os.environ.get("WORLDVIEW_STATE_DIR")
    if env_state:
        return Path(env_state).expanduser()
    dirname = "worldview-demo" if demo else "worldview"
    return Path.home() / ".local" / "state" / dirname


def resolve_default_factory_pods_root() -> Path:
    env_fp = os.environ.get("WORLDVIEW_FACTORY_PODS_ROOT")
    if env_fp:
        return Path(env_fp).expanduser()
    return Path.home() / "factory-pods"


def resolve_default_factory_hub_root() -> Path:
    env_fh = os.environ.get("WORLDVIEW_FACTORY_HUB_ROOT")
    if env_fh:
        return Path(env_fh).expanduser()
    return Path.home() / "factory-hub"


class WorldviewCollector:
    """Collects from all configured local read-only sources into one coherent ProjectionStore."""

    def __init__(
        self,
        *,
        operator_root: Path | None = None,
        runtime_root: Path | None = None,
        state_dir: Path | None = None,
        sidecar_url: str | None = None,
        factory_pods_root: Path | None = None,
        factory_hub_root: Path | None = None,
        include_all_run_kinds: bool = False,
        poll_sidecar: bool = True,
        include_factory_pods: bool = True,
        include_hub_sessions: bool = True,
        include_system_scan: bool = True,
        launch_agents_dir: Path | None = None,
        max_revisions: int = 64,
        demo: bool = False,
    ) -> None:
        self.demo = demo
        self.operator_root = operator_root or resolve_default_operator_root()
        self.runtime_root = runtime_root or resolve_default_runtime_root()
        self.state_dir = state_dir or resolve_default_state_dir(demo=demo)
        self.sidecar_url = sidecar_url or os.environ.get("WORLDVIEW_SIDECAR_URL", "http://127.0.0.1:17890/health")
        self.factory_pods_root = factory_pods_root or resolve_default_factory_pods_root()
        self.factory_hub_root = factory_hub_root or resolve_default_factory_hub_root()
        self.poll_sidecar = poll_sidecar and not demo
        self.include_factory_pods = include_factory_pods
        self.include_hub_sessions = include_hub_sessions
        self.include_system_scan = include_system_scan and not demo
        self.launch_agents_dir = launch_agents_dir

        self.workspaces_path = self.operator_root / "config" / "workspaces.json"
        self.servers_path = self.operator_root / "config" / "servers.json"
        gates_env = os.environ.get("WORLDVIEW_GATES_PATH")
        self.gates_path = Path(gates_env).expanduser() if gates_env else (self.operator_root / "config" / "governance-gates.ts")
        self.runs_index_path = self.runtime_root / "runs" / "index.jsonl"
        self.hub_db_path = self.runtime_root / "hub" / "projects.sqlite"

        self.runs_adapter = RunsAdapter(self.runs_index_path, include_all_kinds=include_all_run_kinds)
        self.layout = LayoutAllocator(self.state_dir)
        self.store = ProjectionStore(max_revisions=max_revisions)

    def collect_once(self, *, observed_at: str | None = None) -> dict:
        now = observed_at or utc_now_iso()
        if self.demo:
            batches = collect_demo_batches(observed_at=now)
        else:
            ws_batch, registered_ws = collect_workspaces(self.workspaces_path, observed_at=now)
            srv_batch = collect_servers(self.servers_path, registered_workspaces=registered_ws, observed_at=now)
            registered_srvs = {s.native_id for s in srv_batch.spaces}
            runs_batch = self.runs_adapter.collect(registered_workspaces=registered_ws, observed_at=now)
            gates_batch = collect_governance_gates(self.gates_path, observed_at=now)

            batches = [ws_batch, srv_batch, runs_batch, gates_batch]
            if self.poll_sidecar:
                batches.append(collect_sidecar_health(self.sidecar_url, observed_at=now))
            if self.include_factory_pods:
                batches.append(
                    collect_factory_pods(
                        self.factory_pods_root,
                        factory_hub_root=self.factory_hub_root,
                        registered_workspaces=registered_ws,
                        observed_at=now,
                    )
                )
            if self.include_hub_sessions:
                batches.append(
                    collect_hub_sessions(
                        self.hub_db_path,
                        registered_workspaces=registered_ws,
                        registered_servers=registered_srvs,
                        observed_at=now,
                    )
                )
            if self.include_system_scan:
                batches.append(
                    collect_system_scan(
                        operator_root=self.operator_root,
                        state_dir=self.state_dir,
                        registered_workspaces=registered_ws,
                        registered_servers=registered_srvs,
                        launch_agents_dir=self.launch_agents_dir,
                        observed_at=now,
                    )
                )

        all_spaces = [sp for b in batches for sp in b.spaces]
        all_entities = [ent for b in batches for ent in b.entities]
        all_conduits = [c for b in batches for c in b.conduits]
        all_pulses = [p for b in batches for p in b.pulses]
        all_coverage = [b.coverage for b in batches]
        all_conflicts = [cf for b in batches for cf in b.conflicts]

        self.layout.assign_all(all_spaces, all_entities)

        return self.store.commit(
            spaces=all_spaces,
            entities=all_entities,
            conduits=all_conduits,
            pulses=all_pulses,
            coverage=all_coverage,
            conflicts=all_conflicts,
            observed_at=now,
        )
