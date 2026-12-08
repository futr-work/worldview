"""Projection contract v0.1: identities, safe evidence, and export validation."""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from worldview import LAYOUT_VERSION, SCHEMA_VERSION

VALID_PROVENANCE = frozenset({"observed", "derived", "configured", "unknown"})
VALID_RESOLUTION = frozenset({"resolved", "unresolved", "unknown"})
VALID_LENSES = frozenset({"containment", "dependency", "execution", "governance", "memory"})
VALID_BANDS = frozenset({"receipt", "sample"})
VALID_COVERAGE_STATUS = frozenset({"ok", "degraded", "unavailable", "stale"})

MAX_STR_LEN = 256
MAX_ID_LEN = 200
MAX_LABEL_LEN = 128
MAX_ATTR_KEYS = 32
MAX_LIST_ITEMS = 32

_SAFE_TOKEN_RE = re.compile(r"^[A-Za-z0-9._:/@#+-]+$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SECRET_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\bsk_[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\b(?:rk|pk)_(?:live|test)_[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\bwhsec_[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\bnpm_[A-Za-z0-9]{36}\b"),
    re.compile(r"\bhf_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bpypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{8,}"),
    re.compile(r"\bxapp-\d-[A-Za-z0-9-]{20,}"),
    re.compile(r"\bdo[opr]_v1_[a-f0-9]{32,}\b"),
    re.compile(r"\bshp(?:at|ca|pa|ss)_[a-fA-F0-9]{32}\b"),
    re.compile(r"\blin_api_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bSG\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)\bbasic\s+[A-Za-z0-9+/=]{12,}"),
    re.compile(
        r"(?i)\b(?:bearer|token|password|passwd|pwd|secret|secret_key|api_key|access_token|private_key|client_secret)\s*[:=]\s*\S+"
    ),
    re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://[^\s/@]*:[^\s/@]+@[^\s/]+"),
    re.compile(r"(?i)-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"),
    re.compile(r"(?i)\bhooks\.slack\.com/(?:services|workflows|triggers)/[A-Za-z0-9/_-]{8,}"),
    re.compile(r"(?i)\bdiscord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_-]{8,}"),
    re.compile(r"\bSK[0-9a-fA-F]{32}\b"),
    re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_-]{30,}"),
)
_ABS_PATH_RE = re.compile(
    r"(?:(?:^|[\s'\"(=,:/])/(?:Users|home|etc|var|private|Volumes|opt|root)|/(?:Users|Volumes))(?:/|$)"
)
_FILE_URI_RE = re.compile(r"(?i)\bfile:/")
_PRIVATE_HOSTNAME_RE = re.compile(r"(?i)\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.ts\.net\b")
_WIN_PATH_RE = re.compile(
    r"(?i)(?:^|[\s'\"(=,:])[A-Z]:(?:\\|/(?:Users|Windows|ProgramData|Program Files|Documents and Settings)(?:/|$))"
)
_SENSITIVE_DOTPATH_RE = re.compile(
    r"(?:^|[\s'\"(=,:])~/\.(?:ssh|aws|gnupg|kube|netrc|npmrc|pypirc|docker|env|git-credentials)(?:/|\b)"
)
# Octets allow leading zeros (010.0.0.1) and are range-checked in _contains_raw_ipv4.
_IPV4_RE = re.compile(r"(?<![0-9A-Za-z.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?![0-9.])")
_ALLOWED_IPV4 = frozenset({"127.0.0.1", "0.0.0.0"})
# Loose candidate scan; ipaddress.IPv6Address decides, so IDs, timestamps, and `std::fs` never match.
_IPV6_CANDIDATE_RE = re.compile(r"(?<![0-9A-Za-z:.])[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,7}(?![0-9A-Za-z:])")


def _contains_raw_ipv4(value: str) -> bool:
    for match in _IPV4_RE.finditer(value):
        octets = [int(part) for part in match.groups()]
        if all(o <= 255 for o in octets) and ".".join(map(str, octets)) not in _ALLOWED_IPV4:
            return True
    return False


def _contains_public_ipv6(value: str) -> bool:
    for match in _IPV6_CANDIDATE_RE.finditer(value):
        try:
            addr = ipaddress.IPv6Address(match.group(0))
        except ValueError:
            continue
        if not (addr.is_loopback or addr.is_unspecified):
            return True
    return False


class ValidationError(ValueError):
    """Raised when a projection record violates Worldview v0.1 export safety rules."""


def utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def qualify_id(adapter: str, kind: str, native_id: str) -> str:
    """Build a collision-free qualified ID preserving adapter, kind, and native ID."""
    for part_name, part in (("adapter", adapter), ("kind", kind), ("native_id", native_id)):
        if not isinstance(part, str) or not part.strip():
            raise ValidationError(f"{part_name} must be a non-empty string")
        if len(part) > 128:
            raise ValidationError(f"{part_name} exceeds maximum length")
    sanitized_native = sanitize_id_component(native_id)
    qualified = f"{adapter}:{kind}:{sanitized_native}"
    if len(qualified) > MAX_ID_LEN:
        raise ValidationError("qualified id exceeds maximum length")
    return qualified


def sanitize_id_component(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValidationError("id component cannot be empty")
    assert_safe_text(cleaned, field_name="id_component", allow_path=False)
    return re.sub(r"[^A-Za-z0-9._@#+-]", "_", cleaned)[:128]


def assert_safe_text(value: str, *, field_name: str, max_len: int = MAX_STR_LEN, allow_path: bool = False) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{field_name} must be a string")
    if len(value) > max_len:
        raise ValidationError(f"{field_name} exceeds max length {max_len}")
    if "\x00" in value or "\n" in value or "\r" in value:
        raise ValidationError(f"{field_name} contains disallowed control characters")
    for pat in _SECRET_PATTERNS:
        if pat.search(value):
            raise ValidationError(f"{field_name} contains secret-shaped content")
    if _contains_raw_ipv4(value) or _contains_public_ipv6(value):
        raise ValidationError(f"{field_name} contains disallowed raw IP address")
    if _PRIVATE_HOSTNAME_RE.search(value):
        raise ValidationError(f"{field_name} contains private network hostname")
    if not allow_path and any(
        pat.search(value) for pat in (_FILE_URI_RE, _ABS_PATH_RE, _WIN_PATH_RE, _SENSITIVE_DOTPATH_RE)
    ):
        raise ValidationError(f"{field_name} contains disallowed host filesystem path")
    return value


def sanitize_attrs(attrs: dict[str, Any] | None) -> dict[str, Any]:
    if not attrs:
        return {}
    if not isinstance(attrs, dict):
        raise ValidationError("attrs must be a dict")
    if len(attrs) > MAX_ATTR_KEYS:
        raise ValidationError(f"attrs exceeds {MAX_ATTR_KEYS} keys")
    out: dict[str, Any] = {}
    for k, v in attrs.items():
        key = assert_safe_text(str(k), field_name="attr_key", max_len=64)
        if v is None or isinstance(v, (bool, int, float)):
            out[key] = v
        elif isinstance(v, str):
            out[key] = assert_safe_text(v, field_name=f"attr:{key}", max_len=MAX_STR_LEN)
        elif isinstance(v, (list, tuple)):
            if len(v) > MAX_LIST_ITEMS:
                raise ValidationError(f"attr:{key} exceeds {MAX_LIST_ITEMS} items")
            clean_list: list[Any] = []
            for item in v:
                if item is None or isinstance(item, (bool, int, float)):
                    clean_list.append(item)
                elif isinstance(item, str):
                    clean_list.append(assert_safe_text(item, field_name=f"attr:{key}[]", max_len=128))
                else:
                    raise ValidationError(f"attr:{key} contains unsupported nested item type")
            out[key] = clean_list
        else:
            raise ValidationError(f"attr:{key} has unsupported value type {type(v).__name__}")
    return out


@dataclass(frozen=True)
class EvidenceHandle:
    source: str
    locator: str
    observed_at: str
    source_time: str | None = None
    content_sha256: str | None = None

    def __post_init__(self) -> None:
        assert_safe_text(self.source, field_name="evidence.source", max_len=64)
        assert_safe_text(self.locator, field_name="evidence.locator", max_len=256)
        assert_safe_text(self.observed_at, field_name="evidence.observed_at", max_len=64)
        if self.source_time is not None:
            assert_safe_text(self.source_time, field_name="evidence.source_time", max_len=64)
        if self.content_sha256 is not None and not _SHA256_RE.match(self.content_sha256):
            raise ValidationError("evidence.content_sha256 must be 64 lowercase hex chars")

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "locator": self.locator,
            "observed_at": self.observed_at,
            "source_time": self.source_time,
            "content_sha256": self.content_sha256,
        }


@dataclass(frozen=True)
class Datum:
    sector: str
    x: float
    y: float
    z: float = 0.0
    layout_version: str = LAYOUT_VERSION

    def __post_init__(self) -> None:
        assert_safe_text(self.sector, field_name="datum.sector", max_len=64)
        assert_safe_text(self.layout_version, field_name="datum.layout_version", max_len=64)

    def to_dict(self) -> dict[str, Any]:
        return {
            "sector": self.sector,
            "x": round(float(self.x), 2),
            "y": round(float(self.y), 2),
            "z": round(float(self.z), 2),
            "layout_version": self.layout_version,
        }


@dataclass
class Space:
    id: str
    adapter: str
    kind: str
    native_id: str
    label: str
    provenance: str
    evidence: list[EvidenceHandle]
    status: str = "active"
    version: str | None = None
    parent_space_id: str | None = None
    datum: Datum | None = None
    attrs: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        assert_safe_text(self.id, field_name="space.id", max_len=MAX_ID_LEN)
        assert_safe_text(self.adapter, field_name="space.adapter", max_len=64)
        assert_safe_text(self.kind, field_name="space.kind", max_len=64)
        assert_safe_text(self.native_id, field_name="space.native_id", max_len=128)
        assert_safe_text(self.label, field_name="space.label", max_len=MAX_LABEL_LEN)
        assert_safe_text(self.status, field_name="space.status", max_len=64)
        if self.version is not None:
            assert_safe_text(self.version, field_name="space.version", max_len=64)
        if self.parent_space_id is not None:
            assert_safe_text(self.parent_space_id, field_name="space.parent_space_id", max_len=MAX_ID_LEN)
        if self.provenance not in VALID_PROVENANCE:
            raise ValidationError(f"invalid provenance: {self.provenance}")
        if not self.evidence:
            raise ValidationError("space requires at least one evidence handle")
        self.attrs = sanitize_attrs(self.attrs)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "adapter": self.adapter,
            "kind": self.kind,
            "native_id": self.native_id,
            "label": self.label,
            "version": self.version,
            "status": self.status,
            "provenance": self.provenance,
            "parent_space_id": self.parent_space_id,
            "datum": self.datum.to_dict() if self.datum else None,
            "attrs": dict(self.attrs),
            "evidence": [e.to_dict() for e in self.evidence],
        }


@dataclass
class Entity:
    id: str
    adapter: str
    kind: str
    native_id: str
    label: str
    provenance: str
    evidence: list[EvidenceHandle]
    status: str = "active"
    version: str | None = None
    space_id: str | None = None
    datum: Datum | None = None
    attrs: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        assert_safe_text(self.id, field_name="entity.id", max_len=MAX_ID_LEN)
        assert_safe_text(self.adapter, field_name="entity.adapter", max_len=64)
        assert_safe_text(self.kind, field_name="entity.kind", max_len=64)
        assert_safe_text(self.native_id, field_name="entity.native_id", max_len=128)
        assert_safe_text(self.label, field_name="entity.label", max_len=MAX_LABEL_LEN)
        assert_safe_text(self.status, field_name="entity.status", max_len=64)
        if self.version is not None:
            assert_safe_text(self.version, field_name="entity.version", max_len=64)
        if self.space_id is not None:
            assert_safe_text(self.space_id, field_name="entity.space_id", max_len=MAX_ID_LEN)
        if self.provenance not in VALID_PROVENANCE:
            raise ValidationError(f"invalid provenance: {self.provenance}")
        if not self.evidence:
            raise ValidationError("entity requires at least one evidence handle")
        self.attrs = sanitize_attrs(self.attrs)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "adapter": self.adapter,
            "kind": self.kind,
            "native_id": self.native_id,
            "label": self.label,
            "version": self.version,
            "status": self.status,
            "provenance": self.provenance,
            "space_id": self.space_id,
            "datum": self.datum.to_dict() if self.datum else None,
            "attrs": dict(self.attrs),
            "evidence": [e.to_dict() for e in self.evidence],
        }


@dataclass
class Conduit:
    id: str
    adapter: str
    relation: str
    lens: str
    source_id: str
    target_id: str
    provenance: str
    resolution: str
    evidence: list[EvidenceHandle]
    attrs: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        assert_safe_text(self.id, field_name="conduit.id", max_len=256)
        assert_safe_text(self.adapter, field_name="conduit.adapter", max_len=64)
        assert_safe_text(self.relation, field_name="conduit.relation", max_len=64)
        assert_safe_text(self.source_id, field_name="conduit.source_id", max_len=MAX_ID_LEN)
        assert_safe_text(self.target_id, field_name="conduit.target_id", max_len=MAX_ID_LEN)
        if self.lens not in VALID_LENSES:
            raise ValidationError(f"invalid lens: {self.lens}")
        if self.provenance not in VALID_PROVENANCE:
            raise ValidationError(f"invalid provenance: {self.provenance}")
        if self.resolution not in VALID_RESOLUTION:
            raise ValidationError(f"invalid resolution: {self.resolution}")
        if not self.evidence:
            raise ValidationError("conduit requires at least one evidence handle")
        self.attrs = sanitize_attrs(self.attrs)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "adapter": self.adapter,
            "relation": self.relation,
            "lens": self.lens,
            "source_id": self.source_id,
            "target_id": self.target_id,
            "provenance": self.provenance,
            "resolution": self.resolution,
            "attrs": dict(self.attrs),
            "evidence": [e.to_dict() for e in self.evidence],
        }


@dataclass
class Pulse:
    id: str
    adapter: str
    band: str
    subject_id: str
    kind: str
    observed_at: str
    provenance: str
    evidence: list[EvidenceHandle]
    status: str = "ok"
    source_time: str | None = None
    metrics: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        assert_safe_text(self.id, field_name="pulse.id", max_len=256)
        assert_safe_text(self.adapter, field_name="pulse.adapter", max_len=64)
        assert_safe_text(self.subject_id, field_name="pulse.subject_id", max_len=MAX_ID_LEN)
        assert_safe_text(self.kind, field_name="pulse.kind", max_len=64)
        assert_safe_text(self.observed_at, field_name="pulse.observed_at", max_len=64)
        assert_safe_text(self.status, field_name="pulse.status", max_len=64)
        if self.band not in VALID_BANDS:
            raise ValidationError(f"invalid pulse band: {self.band}")
        if self.provenance not in VALID_PROVENANCE:
            raise ValidationError(f"invalid provenance: {self.provenance}")
        if self.source_time is not None:
            assert_safe_text(self.source_time, field_name="pulse.source_time", max_len=64)
        if not self.evidence:
            raise ValidationError("pulse requires at least one evidence handle")
        self.metrics = sanitize_attrs(self.metrics)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "adapter": self.adapter,
            "band": self.band,
            "subject_id": self.subject_id,
            "kind": self.kind,
            "status": self.status,
            "observed_at": self.observed_at,
            "source_time": self.source_time,
            "provenance": self.provenance,
            "metrics": dict(self.metrics),
            "evidence": [e.to_dict() for e in self.evidence],
        }


@dataclass
class SourceCoverage:
    source: str
    status: str
    observed_at: str
    record_count: int | None
    error_count: int = 0
    oldest_retained_at: str | None = None
    watermark: str | None = None
    unavailable_metrics: list[str] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    note: str | None = None

    def __post_init__(self) -> None:
        assert_safe_text(self.source, field_name="coverage.source", max_len=64)
        assert_safe_text(self.observed_at, field_name="coverage.observed_at", max_len=64)
        if self.status not in VALID_COVERAGE_STATUS:
            raise ValidationError(f"invalid coverage status: {self.status}")
        if self.note is not None:
            assert_safe_text(self.note, field_name="coverage.note", max_len=256)
        if self.oldest_retained_at is not None:
            assert_safe_text(self.oldest_retained_at, field_name="coverage.oldest_retained_at", max_len=64)
        if self.watermark is not None:
            assert_safe_text(self.watermark, field_name="coverage.watermark", max_len=128)
        self.unavailable_metrics = [
            assert_safe_text(m, field_name="coverage.unavailable_metric", max_len=64)
            for m in self.unavailable_metrics
        ]
        self.gaps = [
            assert_safe_text(g, field_name="coverage.gap", max_len=160)
            for g in self.gaps
        ]

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "status": self.status,
            "observed_at": self.observed_at,
            "oldest_retained_at": self.oldest_retained_at,
            "watermark": self.watermark,
            "record_count": self.record_count,
            "error_count": self.error_count,
            "unavailable_metrics": list(self.unavailable_metrics),
            "gaps": list(self.gaps),
            "note": self.note,
        }


@dataclass(frozen=True)
class Conflict:
    subject_id: str
    field: str
    values: list[Any]
    observed_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "subject_id": self.subject_id,
            "field": self.field,
            "values": list(self.values[:8]),
            "observed_at": self.observed_at,
        }


@dataclass(frozen=True)
class Tombstone:
    id: str
    adapter: str
    withdrawn_at: str
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "adapter": self.adapter,
            "withdrawn_at": self.withdrawn_at,
            "reason": self.reason,
        }


@dataclass
class AdapterBatch:
    source: str
    coverage: SourceCoverage
    spaces: list[Space] = field(default_factory=list)
    entities: list[Entity] = field(default_factory=list)
    conduits: list[Conduit] = field(default_factory=list)
    pulses: list[Pulse] = field(default_factory=list)
    conflicts: list[Conflict] = field(default_factory=list)
    tombstones: list[Tombstone] = field(default_factory=list)


_SNAPSHOT_KEYS = frozenset({
    "schema_version",
    "epoch",
    "revision",
    "layout_version",
    "observed_at",
    "spaces",
    "entities",
    "conduits",
    "pulses",
    "coverage",
    "conflicts",
    "tombstones",
    "truncated",
})


def validate_snapshot_dict(payload: dict[str, Any]) -> dict[str, Any]:
    """Enforce strict v0.1 envelope structure and reject unknown or unsafe fields."""
    if not isinstance(payload, dict):
        raise ValidationError("snapshot must be a JSON object")
    unknown = set(payload.keys()) - _SNAPSHOT_KEYS
    if unknown:
        raise ValidationError(f"unknown top-level snapshot fields: {sorted(unknown)}")
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise ValidationError(f"unexpected schema_version: {payload.get('schema_version')}")
    if not isinstance(payload.get("revision"), int) or payload["revision"] < 0:
        raise ValidationError("revision must be a non-negative integer")
    for list_key in ("spaces", "entities", "conduits", "pulses", "coverage"):
        if not isinstance(payload.get(list_key), list):
            raise ValidationError(f"{list_key} must be a list")
    return payload
