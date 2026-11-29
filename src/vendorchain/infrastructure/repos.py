from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from vendorchain.domain.entities import (
    AssessmentRun,
    AuditEvent,
    CatalogVendor,
    InviteToken,
    Membership,
    Organization,
    TrustEdge,
    User,
    VendorInstance,
)
from vendorchain.domain.entities import (
    Session as DomainSession,
)
from vendorchain.domain.enums import AssessmentKind, Role
from vendorchain.infrastructure import models as m
from vendorchain.infrastructure.mappers import (
    assessment_to_domain,
    audit_to_domain,
    catalog_to_domain,
    edge_to_domain,
    invite_to_domain,
    membership_to_domain,
    org_to_domain,
    rec_to_dict,
    score_to_dict,
    session_to_domain,
    user_to_domain,
    vendor_to_domain,
)


class SqlUserRepo:
    def __init__(self, session: Session) -> None:
        self.s = session

    def add(self, user: User) -> User:
        self.s.add(
            m.UserRow(
                id=user.id,
                email=user.email.lower(),
                password_hash=user.password_hash,
                created_at=user.created_at,
            )
        )
        self.s.flush()
        return user

    def get_by_id(self, user_id: str) -> User | None:
        row = self.s.get(m.UserRow, user_id)
        return user_to_domain(row) if row else None

    def get_by_email(self, email: str) -> User | None:
        row = self.s.scalar(select(m.UserRow).where(m.UserRow.email == email.lower()))
        return user_to_domain(row) if row else None


class SqlOrgRepo:
    def __init__(self, session: Session) -> None:
        self.s = session

    def add(self, org: Organization) -> Organization:
        self.s.add(
            m.OrganizationRow(
                id=org.id,
                name=org.name,
                slug=org.slug,
                industry=org.industry,
                data_criticality=org.data_criticality,
                size_band=org.size_band,
                created_at=org.created_at,
            )
        )
        self.s.flush()
        return org

    def get_by_id(self, org_id: str) -> Organization | None:
        row = self.s.get(m.OrganizationRow, org_id)
        return org_to_domain(row) if row else None

    def get_by_slug(self, slug: str) -> Organization | None:
        row = self.s.scalar(select(m.OrganizationRow).where(m.OrganizationRow.slug == slug))
        return org_to_domain(row) if row else None

    def update(self, org: Organization) -> Organization:
        row = self.s.get(m.OrganizationRow, org.id)
        if not row:
            raise KeyError(org.id)
        row.name = org.name
        row.industry = org.industry
        row.data_criticality = org.data_criticality
        row.size_band = org.size_band
        self.s.flush()
        return org


class SqlMembershipRepo:
    def __init__(self, session: Session) -> None:
        self.s = session

    def add(self, membership: Membership) -> Membership:
        self.s.add(
            m.MembershipRow(
                id=membership.id,
                org_id=membership.org_id,
                user_id=membership.user_id,
                role=membership.role.value,
                invited_by=membership.invited_by,
                created_at=membership.created_at,
            )
        )
        self.s.flush()
        return membership

    def get(self, org_id: str, user_id: str) -> Membership | None:
        row = self.s.scalar(
            select(m.MembershipRow).where(
                m.MembershipRow.org_id == org_id, m.MembershipRow.user_id == user_id
            )
        )
        return membership_to_domain(row) if row else None

    def list_for_user(self, user_id: str) -> list[Membership]:
        rows = self.s.scalars(select(m.MembershipRow).where(m.MembershipRow.user_id == user_id)).all()
        return [membership_to_domain(r) for r in rows]

    def list_for_org(self, org_id: str) -> list[Membership]:
        rows = self.s.scalars(select(m.MembershipRow).where(m.MembershipRow.org_id == org_id)).all()
        return [membership_to_domain(r) for r in rows]

    def update_role(self, org_id: str, user_id: str, role: Role) -> Membership | None:
        row = self.s.scalar(
            select(m.MembershipRow).where(
                m.MembershipRow.org_id == org_id, m.MembershipRow.user_id == user_id
            )
        )
        if not row:
            return None
        row.role = role.value
        self.s.flush()
        return membership_to_domain(row)

    def remove(self, org_id: str, user_id: str) -> None:
        self.s.execute(
            delete(m.MembershipRow).where(
                m.MembershipRow.org_id == org_id, m.MembershipRow.user_id == user_id
            )
        )


class SqlInviteRepo:
    def __init__(self, session: Session) -> None:
        self.s = session

    def add(self, invite: InviteToken) -> InviteToken:
        self.s.add(
            m.InviteRow(
                id=invite.id,
                org_id=invite.org_id,
                email=invite.email.lower(),
                role=invite.role.value,
                token=invite.token,
                created_by=invite.created_by,
                expires_at=invite.expires_at,
                accepted_at=invite.accepted_at,
            )
        )
        self.s.flush()
        return invite

    def get_by_token(self, token: str) -> InviteToken | None:
        row = self.s.scalar(select(m.InviteRow).where(m.InviteRow.token == token))
        return invite_to_domain(row) if row else None

    def mark_accepted(self, invite_id: str, when: datetime) -> None:
        row = self.s.get(m.InviteRow, invite_id)
        if row:
            row.accepted_at = when
            self.s.flush()

    def list_open_for_org(self, org_id: str) -> list[InviteToken]:
        rows = self.s.scalars(
            select(m.InviteRow).where(
                m.InviteRow.org_id == org_id, m.InviteRow.accepted_at.is_(None)
            )
        ).all()
        return [invite_to_domain(r) for r in rows]


class SqlSessionRepo:
    def __init__(self, session: Session) -> None:
        self.s = session

    def add(self, session: DomainSession) -> DomainSession:
        self.s.add(
            m.SessionRow(
                id=session.id,
                user_id=session.user_id,
                token=session.token,
                expires_at=session.expires_at,
                created_at=session.created_at,
            )
        )
        self.s.flush()
        return session

    def get_by_token(self, token: str) -> DomainSession | None:
        row = self.s.scalar(select(m.SessionRow).where(m.SessionRow.token == token))
        return session_to_domain(row) if row else None

    def delete(self, token: str) -> None:
        self.s.execute(delete(m.SessionRow).where(m.SessionRow.token == token))

    def delete_expired(self, now: datetime) -> int:
        result = self.s.execute(delete(m.SessionRow).where(m.SessionRow.expires_at < now))
        return result.rowcount or 0


class SqlCatalogRepo:
    def __init__(self, session: Session) -> None:
        self.s = session

    def upsert(self, vendor: CatalogVendor) -> CatalogVendor:
        row = self.s.scalar(
            select(m.CatalogVendorRow).where(m.CatalogVendorRow.slug == vendor.slug)
        )
        payload = {
            "name": vendor.name,
            "breach_history": [
                {"year": b.year, "summary": b.summary, "severity": b.severity}
                for b in vendor.breach_history
            ],
            "certs": vendor.certs,
            "mfa_support": vendor.mfa_support.value,
            "attack_path_tags": [t.value for t in vendor.attack_path_tags],
            "confidence": vendor.confidence,
            "catalog_version": vendor.catalog_version,
            "notes": vendor.notes,
        }
        if row:
            for k, v in payload.items():
                setattr(row, k, v)
        else:
            self.s.add(m.CatalogVendorRow(id=vendor.id, slug=vendor.slug, **payload))
        self.s.flush()
        return self.get_by_slug(vendor.slug)  # type: ignore[return-value]

    def get_by_id(self, vendor_id: str) -> CatalogVendor | None:
        row = self.s.get(m.CatalogVendorRow, vendor_id)
        return catalog_to_domain(row) if row else None

    def get_by_slug(self, slug: str) -> CatalogVendor | None:
        row = self.s.scalar(select(m.CatalogVendorRow).where(m.CatalogVendorRow.slug == slug))
        return catalog_to_domain(row) if row else None

    def list_all(self) -> list[CatalogVendor]:
        rows = self.s.scalars(select(m.CatalogVendorRow).order_by(m.CatalogVendorRow.name)).all()
        return [catalog_to_domain(r) for r in rows]


class SqlVendorGraphRepo:
    def __init__(self, session: Session) -> None:
        self.s = session

    def add_vendor(self, vendor: VendorInstance) -> VendorInstance:
        self.s.add(
            m.VendorInstanceRow(
                id=vendor.id,
                org_id=vendor.org_id,
                name=vendor.name,
                role_category=vendor.role_category.value,
                access_level=vendor.access_level.value,
                data_classes=[d.value for d in vendor.data_classes],
                catalog_vendor_id=vendor.catalog_vendor_id,
                controls=[c.value for c in vendor.controls],
                unverified=vendor.unverified,
                notes=vendor.notes,
            )
        )
        self.s.flush()
        return vendor

    def update_vendor(self, vendor: VendorInstance) -> VendorInstance:
        row = self.s.get(m.VendorInstanceRow, vendor.id)
        if not row or row.org_id != vendor.org_id:
            raise KeyError(vendor.id)
        row.name = vendor.name
        row.role_category = vendor.role_category.value
        row.access_level = vendor.access_level.value
        row.data_classes = [d.value for d in vendor.data_classes]
        row.catalog_vendor_id = vendor.catalog_vendor_id
        row.controls = [c.value for c in vendor.controls]
        row.unverified = vendor.unverified
        row.notes = vendor.notes
        self.s.flush()
        return vendor

    def get_vendor(self, org_id: str, vendor_id: str) -> VendorInstance | None:
        row = self.s.get(m.VendorInstanceRow, vendor_id)
        if not row or row.org_id != org_id:
            return None
        return vendor_to_domain(row)

    def list_vendors(self, org_id: str) -> list[VendorInstance]:
        rows = self.s.scalars(
            select(m.VendorInstanceRow).where(m.VendorInstanceRow.org_id == org_id)
        ).all()
        return [vendor_to_domain(r) for r in rows]

    def delete_vendor(self, org_id: str, vendor_id: str) -> None:
        row = self.s.get(m.VendorInstanceRow, vendor_id)
        if row and row.org_id == org_id:
            self.s.delete(row)
            self.s.flush()

    def add_edge(self, edge: TrustEdge) -> TrustEdge:
        self.s.add(
            m.TrustEdgeRow(
                id=edge.id,
                org_id=edge.org_id,
                from_vendor_id=edge.from_vendor_id,
                to_vendor_id=edge.to_vendor_id,
                strength=edge.strength,
                edge_type=edge.edge_type,
                attack_path_tag=edge.attack_path_tag.value if edge.attack_path_tag else None,
            )
        )
        self.s.flush()
        return edge

    def list_edges(self, org_id: str) -> list[TrustEdge]:
        rows = self.s.scalars(
            select(m.TrustEdgeRow).where(m.TrustEdgeRow.org_id == org_id)
        ).all()
        return [edge_to_domain(r) for r in rows]

    def delete_edge(self, org_id: str, edge_id: str) -> None:
        row = self.s.get(m.TrustEdgeRow, edge_id)
        if row and row.org_id == org_id:
            self.s.delete(row)
            self.s.flush()

    def replace_graph(
        self, org_id: str, vendors: list[VendorInstance], edges: list[TrustEdge]
    ) -> None:
        # Delete edges then vendors for org
        self.s.execute(delete(m.TrustEdgeRow).where(m.TrustEdgeRow.org_id == org_id))
        self.s.execute(delete(m.VendorInstanceRow).where(m.VendorInstanceRow.org_id == org_id))
        self.s.flush()
        for v in vendors:
            v.org_id = org_id
            self.add_vendor(v)
        for e in edges:
            e.org_id = org_id
            self.add_edge(e)


class SqlAssessmentRepo:
    def __init__(self, session: Session) -> None:
        self.s = session

    def add(self, run: AssessmentRun) -> AssessmentRun:
        self.s.add(
            m.AssessmentRunRow(
                id=run.id,
                org_id=run.org_id,
                kind=run.kind.value,
                scoring_model_version=run.scoring_model_version,
                created_by=run.created_by,
                parent_run_id=run.parent_run_id,
                scenario_label=run.scenario_label,
                meta_json=run.meta,
                scores_json=[score_to_dict(s) for s in run.scores],
                recommendations_json=[rec_to_dict(r) for r in run.recommendations],
                created_at=run.created_at,
            )
        )
        self.s.flush()
        return run

    def get(self, org_id: str, run_id: str) -> AssessmentRun | None:
        row = self.s.get(m.AssessmentRunRow, run_id)
        if not row or row.org_id != org_id:
            return None
        return assessment_to_domain(row)

    def list_for_org(
        self, org_id: str, limit: int = 50, kind: AssessmentKind | None = None
    ) -> list[AssessmentRun]:
        q = select(m.AssessmentRunRow).where(m.AssessmentRunRow.org_id == org_id)
        if kind is not None:
            q = q.where(m.AssessmentRunRow.kind == kind.value)
        rows = self.s.scalars(
            q.order_by(m.AssessmentRunRow.created_at.desc()).limit(limit)
        ).all()
        return [assessment_to_domain(r) for r in rows]


class SqlAuditRepo:
    def __init__(self, session: Session) -> None:
        self.s = session

    def add(self, event: AuditEvent) -> AuditEvent:
        self.s.add(
            m.AuditEventRow(
                id=event.id,
                org_id=event.org_id,
                actor_id=event.actor_id,
                action=event.action,
                payload=event.payload,
                created_at=event.created_at,
            )
        )
        self.s.flush()
        return event

    def list_for_org(self, org_id: str, limit: int = 100) -> list[AuditEvent]:
        rows = self.s.scalars(
            select(m.AuditEventRow)
            .where(m.AuditEventRow.org_id == org_id)
            .order_by(m.AuditEventRow.created_at.desc())
            .limit(limit)
        ).all()
        return [audit_to_domain(r) for r in rows]
