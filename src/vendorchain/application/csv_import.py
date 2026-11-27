from __future__ import annotations

import csv
import io
from dataclasses import dataclass

from vendorchain.application.errors import ValidationError
from vendorchain.application.vendor_service import VendorGraphService
from vendorchain.domain.enums import AccessLevel, DataClass, RoleCategory


@dataclass
class CsvImportResult:
    vendors_created: int
    edges_created: int
    skipped: list[str]
    warnings: list[str]


def _norm(s: str | None) -> str:
    return (s or "").strip()


def _split_multi(raw: str) -> list[str]:
    if not raw:
        return []
    parts = []
    for chunk in raw.replace(";", "|").split("|"):
        chunk = chunk.strip()
        if chunk:
            parts.append(chunk)
    return parts


def _parse_enum(enum_cls, value: str, field: str):
    key = value.strip().lower().replace(" ", "_").replace("-", "_")
    try:
        return enum_cls(key)
    except ValueError as e:
        allowed = ", ".join(x.value for x in enum_cls)
        raise ValidationError(f"Invalid {field} '{value}'. Use one of: {allowed}") from e


def _is_org_target(name: str) -> bool:
    n = name.strip().lower()
    return n in {"", "you", "your business", "org", "me", "self", "(your business)"}


def import_vendors_csv(
    *,
    actor_id: str,
    org_id: str,
    csv_text: str,
    vendors_svc: VendorGraphService,
) -> CsvImportResult:
    text = csv_text.strip()
    if not text:
        raise ValidationError("CSV is empty")

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValidationError("CSV needs a header row")

    headers = {h.strip().lower(): h for h in reader.fieldnames if h}
    required = ("name", "role_category", "access_level")
    for r in required:
        if r not in headers:
            raise ValidationError(
                "CSV must include columns: name, role_category, access_level "
                "(optional: data_classes, catalog_slug, can_reach, strength)"
            )

    def col(row: dict, key: str, default: str = "") -> str:
        src = headers.get(key)
        if not src:
            return default
        return _norm(row.get(src))

    existing = {v.name.lower(): v for v in vendors_svc.list_vendors(actor_id, org_id)}
    created_names: dict[str, str] = {}  # lower name -> id
    edge_specs: list[tuple[str, str, float]] = []  # from_name, to_name_or_org, strength
    skipped: list[str] = []
    warnings: list[str] = []
    vendors_created = 0

    rows = list(reader)
    if not rows:
        raise ValidationError("CSV has no vendor rows")

    # Pass 1: create / resolve vendors
    for i, row in enumerate(rows, start=2):
        name = col(row, "name")
        if not name:
            skipped.append(f"row {i}: missing name")
            continue
        role = col(row, "role_category", "other") or "other"
        access = col(row, "access_level", "read") or "read"
        data_raw = col(row, "data_classes")
        catalog = col(row, "catalog_slug") or None
        can_reach = col(row, "can_reach")
        strength_raw = col(row, "strength", "0.7") or "0.7"

        key = name.lower()
        if key in existing:
            vid = existing[key].id
            created_names[key] = vid
            warnings.append(f"row {i}: '{name}' already exists — reused for connections")
        elif key in created_names:
            vid = created_names[key]
        else:
            try:
                role_e = _parse_enum(RoleCategory, role, "role_category")
                access_e = _parse_enum(AccessLevel, access, "access_level")
                data_classes = []
                for d in _split_multi(data_raw):
                    data_classes.append(_parse_enum(DataClass, d, "data_classes"))
                vendor = vendors_svc.add_vendor(
                    actor_id,
                    org_id,
                    name=name,
                    role_category=role_e,
                    access_level=access_e,
                    data_classes=data_classes,
                    catalog_slug=catalog,
                )
                created_names[key] = vendor.id
                existing[key] = vendor
                vendors_created += 1
            except ValidationError as e:
                skipped.append(f"row {i}: {e}")
                continue

        try:
            strength = float(strength_raw)
        except ValueError:
            warnings.append(f"row {i}: bad strength '{strength_raw}', using 0.7")
            strength = 0.7
        strength = max(0.0, min(1.0, strength))

        targets = _split_multi(can_reach) if can_reach else [""]
        for t in targets:
            edge_specs.append((name, t if t else "", strength))

    # Pass 2: create edges (can_reach = who this vendor can reach if hacked)
    edges_created = 0
    name_to_id = {**{k: v.id for k, v in existing.items()}, **created_names}

    for from_name, to_name, strength in edge_specs:
        from_id = name_to_id.get(from_name.lower())
        if not from_id:
            continue
        if _is_org_target(to_name):
            to_id = None
        else:
            to_id = name_to_id.get(to_name.lower())
            if not to_id:
                warnings.append(
                    f"connection skipped: '{from_name}' → '{to_name}' (target not in CSV or list)"
                )
                continue
            if to_id == from_id:
                warnings.append(f"connection skipped: '{from_name}' cannot reach itself")
                continue
        try:
            vendors_svc.add_edge(
                actor_id,
                org_id,
                from_vendor_id=from_id,
                to_vendor_id=to_id,
                strength=strength,
            )
            edges_created += 1
        except ValidationError as e:
            warnings.append(f"connection '{from_name}' → '{to_name or 'Your business'}': {e}")

    if vendors_created == 0 and edges_created == 0:
        raise ValidationError(
            "Nothing imported. Check names and columns, or use the blank template CSV."
            + ((" " + "; ".join(skipped[:3])) if skipped else "")
        )

    return CsvImportResult(
        vendors_created=vendors_created,
        edges_created=edges_created,
        skipped=skipped,
        warnings=warnings,
    )
