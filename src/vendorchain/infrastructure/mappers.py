from __future__ import annotations

from vendorchain.domain.entities import (
    AssessmentRun,
    AuditEvent,
    BreachRecord,
    CatalogVendor,
    InviteToken,
    Membership,
    Organization,
    PathStep,
    Recommendation,
    RiskPath,
    Session,
    TrustEdge,
    User,
    VendorInstance,
    VendorScore,
)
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
from vendorchain.infrastructure import models as m


def user_to_domain(row: m.UserRow) -> User:
    return User(
        id=row.id,
        email=row.email,
        password_hash=row.password_hash,
        created_at=row.created_at,
    )


def org_to_domain(row: m.OrganizationRow) -> Organization:
    return Organization(
        id=row.id,
        name=row.name,
        slug=row.slug,
        industry=row.industry,
        data_criticality=row.data_criticality,
        size_band=row.size_band,
        created_at=row.created_at,
    )


def membership_to_domain(row: m.MembershipRow) -> Membership:
    return Membership(
        id=row.id,
        org_id=row.org_id,
        user_id=row.user_id,
        role=Role(row.role),
        invited_by=row.invited_by,
        created_at=row.created_at,
    )


def invite_to_domain(row: m.InviteRow) -> InviteToken:
    return InviteToken(
        id=row.id,
        org_id=row.org_id,
        email=row.email,
        role=Role(row.role),
        token=row.token,
        created_by=row.created_by,
        expires_at=row.expires_at,
        accepted_at=row.accepted_at,
    )


def session_to_domain(row: m.SessionRow) -> Session:
    return Session(
        id=row.id,
        user_id=row.user_id,
        token=row.token,
        expires_at=row.expires_at,
        created_at=row.created_at,
    )


def catalog_to_domain(row: m.CatalogVendorRow) -> CatalogVendor:
    breaches = [
        BreachRecord(
            year=int(b.get("year", 0)),
            summary=str(b.get("summary", "")),
            severity=float(b.get("severity", 0.5)),
        )
        for b in (row.breach_history or [])
    ]
    tags = [AttackPathTag(t) for t in (row.attack_path_tags or [])]
    return CatalogVendor(
        id=row.id,
        slug=row.slug,
        name=row.name,
        breach_history=breaches,
        certs=list(row.certs or []),
        mfa_support=MfaSupport(row.mfa_support),
        attack_path_tags=tags,
        confidence=row.confidence,
        catalog_version=row.catalog_version,
        notes=row.notes or "",
    )


def vendor_to_domain(row: m.VendorInstanceRow) -> VendorInstance:
    return VendorInstance(
        id=row.id,
        org_id=row.org_id,
        name=row.name,
        role_category=RoleCategory(row.role_category),
        access_level=AccessLevel(row.access_level),
        data_classes=[DataClass(d) for d in (row.data_classes or [])],
        catalog_vendor_id=row.catalog_vendor_id,
        controls=[ControlType(c) for c in (row.controls or [])],
        unverified=bool(row.unverified),
        notes=row.notes or "",
    )


def edge_to_domain(row: m.TrustEdgeRow) -> TrustEdge:
    tag = AttackPathTag(row.attack_path_tag) if row.attack_path_tag else None
    return TrustEdge(
        id=row.id,
        org_id=row.org_id,
        from_vendor_id=row.from_vendor_id,
        to_vendor_id=row.to_vendor_id,
        strength=row.strength,
        edge_type=row.edge_type,
        attack_path_tag=tag,
    )


def _path_from_dict(d: dict) -> RiskPath:
    nodes = [PathStep(vendor_id=n["vendor_id"], vendor_name=n["vendor_name"]) for n in d.get("nodes", [])]
    return RiskPath(nodes=nodes, attenuation=float(d.get("attenuation", 0)), label=d.get("label", ""))


def _score_from_dict(d: dict) -> VendorScore:
    return VendorScore(
        vendor_id=d["vendor_id"],
        vendor_name=d["vendor_name"],
        access=float(d["access"]),
        weakness=float(d["weakness"]),
        damage=float(d["damage"]),
        standalone_risk=float(d["standalone_risk"]),
        chain_risk=float(d["chain_risk"]),
        chain_influx=float(d.get("chain_influx", 0)),
        chain_reach=float(d.get("chain_reach", 0)),
        confidence=float(d.get("confidence", 0)),
        top_paths=[_path_from_dict(p) for p in d.get("top_paths", [])],
        unverified=bool(d.get("unverified", False)),
        concentration_flag=bool(d.get("concentration_flag", False)),
    )


def _rec_from_dict(d: dict) -> Recommendation:
    return Recommendation(
        vendor_id=d["vendor_id"],
        vendor_name=d["vendor_name"],
        action=RecommendationAction(d["action"]),
        rationale=d.get("rationale", ""),
        expected_delta=float(d.get("expected_delta", 0)),
    )


def score_to_dict(s: VendorScore) -> dict:
    return {
        "vendor_id": s.vendor_id,
        "vendor_name": s.vendor_name,
        "access": s.access,
        "weakness": s.weakness,
        "damage": s.damage,
        "standalone_risk": s.standalone_risk,
        "chain_risk": s.chain_risk,
        "chain_influx": s.chain_influx,
        "chain_reach": s.chain_reach,
        "confidence": s.confidence,
        "top_paths": [
            {
                "attenuation": p.attenuation,
                "label": p.label,
                "nodes": [{"vendor_id": n.vendor_id, "vendor_name": n.vendor_name} for n in p.nodes],
            }
            for p in s.top_paths
        ],
        "unverified": s.unverified,
        "concentration_flag": s.concentration_flag,
    }


def rec_to_dict(r: Recommendation) -> dict:
    return {
        "vendor_id": r.vendor_id,
        "vendor_name": r.vendor_name,
        "action": r.action.value,
        "rationale": r.rationale,
        "expected_delta": r.expected_delta,
    }


def assessment_to_domain(row: m.AssessmentRunRow) -> AssessmentRun:
    return AssessmentRun(
        id=row.id,
        org_id=row.org_id,
        kind=AssessmentKind(row.kind),
        scoring_model_version=row.scoring_model_version,
        created_by=row.created_by,
        parent_run_id=row.parent_run_id,
        scenario_label=row.scenario_label,
        meta=dict(row.meta_json or {}),
        scores=[_score_from_dict(s) for s in (row.scores_json or [])],
        recommendations=[_rec_from_dict(r) for r in (row.recommendations_json or [])],
        created_at=row.created_at,
    )


def audit_to_domain(row: m.AuditEventRow) -> AuditEvent:
    return AuditEvent(
        id=row.id,
        org_id=row.org_id,
        actor_id=row.actor_id,
        action=row.action,
        payload=dict(row.payload or {}),
        created_at=row.created_at,
    )
