from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from vendorchain.domain.enums import (
    AccessLevel,
    AssessmentKind,
    AttackPathTag,
    ControlType,
    DataClass,
    MfaSupport,
    RecommendationAction,
    Role,
    RoleCategory,
)


def new_id() -> str:
    return str(uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class User:
    email: str
    password_hash: str
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)


@dataclass
class Organization:
    name: str
    slug: str
    industry: str = "other"
    data_criticality: float = 0.5  # 0..1
    size_band: str = "small"
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)


@dataclass
class Membership:
    org_id: str
    user_id: str
    role: Role
    invited_by: str | None = None
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)


@dataclass
class InviteToken:
    org_id: str
    email: str
    role: Role
    token: str
    created_by: str
    expires_at: datetime
    id: str = field(default_factory=new_id)
    accepted_at: datetime | None = None


@dataclass
class BreachRecord:
    year: int
    summary: str
    severity: float = 0.5  # 0..1


@dataclass
class CatalogVendor:
    slug: str
    name: str
    breach_history: list[BreachRecord] = field(default_factory=list)
    certs: list[str] = field(default_factory=list)
    mfa_support: MfaSupport = MfaSupport.UNKNOWN
    attack_path_tags: list[AttackPathTag] = field(default_factory=list)
    confidence: float = 0.5
    catalog_version: str = "1"
    notes: str = ""
    id: str = field(default_factory=new_id)


@dataclass
class VendorInstance:
    org_id: str
    name: str
    role_category: RoleCategory
    access_level: AccessLevel
    data_classes: list[DataClass] = field(default_factory=list)
    catalog_vendor_id: str | None = None
    controls: list[ControlType] = field(default_factory=list)
    unverified: bool = False
    notes: str = ""
    id: str = field(default_factory=new_id)


@dataclass
class TrustEdge:
    org_id: str
    from_vendor_id: str
    to_vendor_id: str | None  # None means edge into ORG sink
    strength: float = 0.7  # 0..1
    edge_type: str = "trust"
    attack_path_tag: AttackPathTag | None = None
    id: str = field(default_factory=new_id)

    def __post_init__(self) -> None:
        if not 0.0 <= self.strength <= 1.0:
            raise ValueError("strength must be in [0, 1]")


@dataclass
class PathStep:
    vendor_id: str
    vendor_name: str


@dataclass
class RiskPath:
    nodes: list[PathStep]
    attenuation: float
    label: str = ""


@dataclass
class VendorScore:
    vendor_id: str
    vendor_name: str
    access: float
    weakness: float
    damage: float
    standalone_risk: float
    chain_risk: float
    chain_influx: float
    confidence: float
    top_paths: list[RiskPath] = field(default_factory=list)
    unverified: bool = False
    concentration_flag: bool = False
    # Increase in damage from what this vendor can reach through outbound trust.
    chain_reach: float = 0.0


@dataclass
class Recommendation:
    vendor_id: str
    vendor_name: str
    action: RecommendationAction
    rationale: str
    expected_delta: float = 0.0
    # Concrete steps the UI can offer (MFA, allowlist, …)
    suggested_controls: list[str] = field(default_factory=list)
    suggested_access: str | None = None


@dataclass
class AssessmentRun:
    org_id: str
    kind: AssessmentKind
    scoring_model_version: str
    created_by: str
    scores: list[VendorScore] = field(default_factory=list)
    recommendations: list[Recommendation] = field(default_factory=list)
    parent_run_id: str | None = None
    scenario_label: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)


@dataclass
class AuditEvent:
    org_id: str
    actor_id: str
    action: str
    payload: dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)


@dataclass
class Session:
    user_id: str
    token: str
    expires_at: datetime
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)


ORG_SINK_ID = "__ORG__"
# How the organization node is shown to people in paths and advice.
ORG_DISPLAY_NAME = "Your business"
