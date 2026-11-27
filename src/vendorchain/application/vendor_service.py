from __future__ import annotations

from vendorchain.application.authz import require_membership, require_org, require_write
from vendorchain.application.errors import NotFoundError, ValidationError
from vendorchain.application.ports import (
    AuditRepo,
    CatalogRepo,
    MembershipRepo,
    OrgRepo,
    UnitOfWork,
    VendorGraphRepo,
)
from vendorchain.domain.entities import AuditEvent, TrustEdge, VendorInstance
from vendorchain.domain.enums import (
    AccessLevel,
    AttackPathTag,
    ControlType,
    DataClass,
    RoleCategory,
)
from vendorchain.infrastructure.settings import get_settings


class VendorGraphService:
    def __init__(
        self,
        orgs: OrgRepo,
        memberships: MembershipRepo,
        graph: VendorGraphRepo,
        catalog: CatalogRepo,
        audit: AuditRepo,
        uow: UnitOfWork,
    ) -> None:
        self.orgs = orgs
        self.memberships = memberships
        self.graph = graph
        self.catalog = catalog
        self.audit = audit
        self.uow = uow
        self.settings = get_settings()

    def list_vendors(self, actor_id: str, org_id: str) -> list[VendorInstance]:
        require_membership(self.memberships, org_id, actor_id)
        return self.graph.list_vendors(org_id)

    def list_edges(self, actor_id: str, org_id: str) -> list[TrustEdge]:
        require_membership(self.memberships, org_id, actor_id)
        return self.graph.list_edges(org_id)

    def add_vendor(
        self,
        actor_id: str,
        org_id: str,
        *,
        name: str,
        role_category: RoleCategory,
        access_level: AccessLevel,
        data_classes: list[DataClass],
        catalog_slug: str | None = None,
        controls: list[ControlType] | None = None,
        unverified: bool | None = None,
        notes: str = "",
    ) -> VendorInstance:
        require_write(self.memberships, org_id, actor_id)
        require_org(self.orgs, org_id)
        existing = self.graph.list_vendors(org_id)
        if len(existing) >= self.settings.max_vendors_per_org:
            raise ValidationError("vendor limit reached for organization")
        name = name.strip()
        if not name:
            raise ValidationError("name required")

        catalog_id = None
        is_unverified = True if unverified is None else unverified
        if catalog_slug:
            cat = self.catalog.get_by_slug(catalog_slug)
            if not cat:
                raise NotFoundError(f"catalog vendor '{catalog_slug}' not found")
            catalog_id = cat.id
            is_unverified = False if unverified is None else unverified

        vendor = VendorInstance(
            org_id=org_id,
            name=name,
            role_category=role_category,
            access_level=access_level,
            data_classes=data_classes,
            catalog_vendor_id=catalog_id,
            controls=controls or [],
            unverified=is_unverified or catalog_id is None,
            notes=notes,
        )
        self.graph.add_vendor(vendor)
        self.audit.add(
            AuditEvent(
                org_id=org_id,
                actor_id=actor_id,
                action="vendor.add",
                payload={"vendor_id": vendor.id, "name": name},
            )
        )
        self.uow.commit()
        return vendor

    def update_vendor(self, actor_id: str, org_id: str, vendor: VendorInstance) -> VendorInstance:
        require_write(self.memberships, org_id, actor_id)
        if vendor.org_id != org_id:
            raise ValidationError("org mismatch")
        existing = self.graph.get_vendor(org_id, vendor.id)
        if not existing:
            raise NotFoundError("vendor not found")
        self.graph.update_vendor(vendor)
        self.audit.add(
            AuditEvent(
                org_id=org_id,
                actor_id=actor_id,
                action="vendor.update",
                payload={"vendor_id": vendor.id},
            )
        )
        self.uow.commit()
        return vendor

    def delete_vendor(self, actor_id: str, org_id: str, vendor_id: str) -> None:
        require_write(self.memberships, org_id, actor_id)
        if not self.graph.get_vendor(org_id, vendor_id):
            raise NotFoundError("vendor not found")
        # Remove incident edges first
        for e in self.graph.list_edges(org_id):
            if e.from_vendor_id == vendor_id or e.to_vendor_id == vendor_id:
                self.graph.delete_edge(org_id, e.id)
        self.graph.delete_vendor(org_id, vendor_id)
        self.audit.add(
            AuditEvent(
                org_id=org_id,
                actor_id=actor_id,
                action="vendor.delete",
                payload={"vendor_id": vendor_id},
            )
        )
        self.uow.commit()

    def clear_vendors(self, actor_id: str, org_id: str) -> dict[str, int]:
        """Remove every vendor and connection for this business."""
        require_write(self.memberships, org_id, actor_id)
        require_org(self.orgs, org_id)
        edges = list(self.graph.list_edges(org_id))
        vendors = list(self.graph.list_vendors(org_id))
        for e in edges:
            self.graph.delete_edge(org_id, e.id)
        for v in vendors:
            self.graph.delete_vendor(org_id, v.id)
        self.audit.add(
            AuditEvent(
                org_id=org_id,
                actor_id=actor_id,
                action="vendor.clear",
                payload={"vendors": len(vendors), "edges": len(edges)},
            )
        )
        self.uow.commit()
        return {"vendors_removed": len(vendors), "edges_removed": len(edges)}

    def add_edge(
        self,
        actor_id: str,
        org_id: str,
        *,
        from_vendor_id: str,
        to_vendor_id: str | None,
        strength: float = 0.7,
        attack_path_tag: AttackPathTag | None = None,
    ) -> TrustEdge:
        require_write(self.memberships, org_id, actor_id)
        if len(self.graph.list_edges(org_id)) >= self.settings.max_edges_per_org:
            raise ValidationError("edge limit reached for organization")
        if not 0.0 <= strength <= 1.0:
            raise ValidationError("strength must be in [0,1]")
        if not self.graph.get_vendor(org_id, from_vendor_id):
            raise NotFoundError("from vendor not found")
        if to_vendor_id is not None and not self.graph.get_vendor(org_id, to_vendor_id):
            raise NotFoundError("to vendor not found")
        edge = TrustEdge(
            org_id=org_id,
            from_vendor_id=from_vendor_id,
            to_vendor_id=to_vendor_id,
            strength=strength,
            attack_path_tag=attack_path_tag,
        )
        self.graph.add_edge(edge)
        self.audit.add(
            AuditEvent(
                org_id=org_id,
                actor_id=actor_id,
                action="edge.add",
                payload={"edge_id": edge.id},
            )
        )
        self.uow.commit()
        return edge

    def delete_edge(self, actor_id: str, org_id: str, edge_id: str) -> None:
        require_write(self.memberships, org_id, actor_id)
        self.graph.delete_edge(org_id, edge_id)
        self.audit.add(
            AuditEvent(
                org_id=org_id,
                actor_id=actor_id,
                action="edge.delete",
                payload={"edge_id": edge_id},
            )
        )
        self.uow.commit()

    def replace_graph(
        self,
        actor_id: str,
        org_id: str,
        vendors: list[VendorInstance],
        edges: list[TrustEdge],
    ) -> None:
        require_write(self.memberships, org_id, actor_id)
        if len(vendors) > self.settings.max_vendors_per_org:
            raise ValidationError("too many vendors")
        if len(edges) > self.settings.max_edges_per_org:
            raise ValidationError("too many edges")
        self.graph.replace_graph(org_id, vendors, edges)
        self.audit.add(
            AuditEvent(
                org_id=org_id,
                actor_id=actor_id,
                action="graph.replace",
                payload={"vendors": len(vendors), "edges": len(edges)},
            )
        )
        self.uow.commit()
