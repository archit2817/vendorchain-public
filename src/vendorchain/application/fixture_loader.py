from __future__ import annotations

import json
from pathlib import Path

from vendorchain.application.errors import ValidationError
from vendorchain.application.org_service import OrgService
from vendorchain.application.ports import CatalogRepo
from vendorchain.application.vendor_service import VendorGraphService
from vendorchain.domain.entities import TrustEdge, VendorInstance
from vendorchain.domain.enums import (
    AccessLevel,
    AttackPathTag,
    ControlType,
    DataClass,
    RoleCategory,
)
from vendorchain.infrastructure.settings import get_settings


def fixture_path(name: str) -> Path:
    data_dir = get_settings().resolved_data_dir().resolve()
    path = (data_dir / "fixtures" / name).resolve()
    if not str(path).startswith(str(data_dir)):
        raise ValidationError("fixture path outside data directory")
    if not path.is_file():
        raise ValidationError(f"fixture not found: {name}")
    return path


def load_fixture_dict(name: str) -> dict:
    return json.loads(fixture_path(name).read_text(encoding="utf-8"))


def apply_fixture_to_org(
    *,
    actor_id: str,
    org_id: str,
    fixture_name: str,
    vendors_svc: VendorGraphService,
    catalog: CatalogRepo,
) -> tuple[list[VendorInstance], list[TrustEdge]]:
    raw = load_fixture_dict(fixture_name)
    key_to_id: dict[str, str] = {}
    vendors: list[VendorInstance] = []
    for item in raw["vendors"]:
        catalog_id = None
        slug = item.get("catalog_slug")
        unverified = bool(item.get("unverified", False))
        if slug:
            cat = catalog.get_by_slug(slug)
            if cat:
                catalog_id = cat.id
                unverified = False
            else:
                unverified = True
        v = VendorInstance(
            org_id=org_id,
            name=item["name"],
            role_category=RoleCategory(item["role_category"]),
            access_level=AccessLevel(item["access_level"]),
            data_classes=[DataClass(d) for d in item.get("data_classes", [])],
            catalog_vendor_id=catalog_id,
            controls=[ControlType(c) for c in item.get("controls", [])],
            unverified=unverified or catalog_id is None,
        )
        key_to_id[item["key"]] = v.id
        vendors.append(v)

    edges: list[TrustEdge] = []
    for e in raw.get("edges", []):
        to_key = e.get("to")
        to_id = None if to_key is None else key_to_id[to_key]
        tag = AttackPathTag(e["attack_path_tag"]) if e.get("attack_path_tag") else None
        edges.append(
            TrustEdge(
                org_id=org_id,
                from_vendor_id=key_to_id[e["from"]],
                to_vendor_id=to_id,
                strength=float(e.get("strength", 0.7)),
                attack_path_tag=tag,
            )
        )

    vendors_svc.replace_graph(actor_id, org_id, vendors, edges)
    return vendors, edges


def create_org_from_fixture(
    *,
    actor_id: str,
    fixture_name: str,
    org_svc: OrgService,
    vendors_svc: VendorGraphService,
    catalog: CatalogRepo,
    slug_suffix: str = "",
    as_example: bool = True,
) -> str:
    raw = load_fixture_dict(fixture_name)
    slug = ("example-" if as_example else "") + raw["slug"] + (f"-{slug_suffix}" if slug_suffix else "")
    # ensure unique slug
    base = slug
    i = 1
    while org_svc.orgs.get_by_slug(slug):
        slug = f"{base}-{i}"
        i += 1
    display_name = raw["name"]
    if as_example and not display_name.startswith("Example —"):
        display_name = f"Example — {display_name}"
    org = org_svc.create_org(
        actor_id,
        name=display_name,
        slug=slug,
        industry=raw.get("industry", "other"),
        data_criticality=float(raw.get("data_criticality", 0.5)),
        size_band=raw.get("size_band", "small"),
    )
    apply_fixture_to_org(
        actor_id=actor_id,
        org_id=org.id,
        fixture_name=fixture_name,
        vendors_svc=vendors_svc,
        catalog=catalog,
    )
    return org.id
