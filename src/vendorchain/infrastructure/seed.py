from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy.orm import Session

from vendorchain.domain.entities import BreachRecord, CatalogVendor
from vendorchain.domain.enums import AttackPathTag, MfaSupport
from vendorchain.infrastructure.db import create_all, get_session_factory, session_scope
from vendorchain.infrastructure.repos import SqlCatalogRepo
from vendorchain.infrastructure.settings import get_settings, repo_root


def catalog_path() -> Path:
    return get_settings().resolved_data_dir() / "catalog" / "vendors_v1.json"


def load_catalog_json(path: Path | None = None) -> list[CatalogVendor]:
    p = path or catalog_path()
    # Path traversal guard: must live under data dir
    data_dir = get_settings().resolved_data_dir().resolve()
    resolved = p.resolve()
    if not str(resolved).startswith(str(data_dir)):
        raise ValueError("catalog path outside data directory")
    raw = json.loads(resolved.read_text(encoding="utf-8"))
    version = str(raw.get("catalog_version", "1"))
    vendors: list[CatalogVendor] = []
    for item in raw.get("vendors", []):
        breaches = [
            BreachRecord(
                year=int(b["year"]),
                summary=str(b["summary"]),
                severity=float(b.get("severity", 0.5)),
            )
            for b in item.get("breach_history", [])
        ]
        tags = [AttackPathTag(t) for t in item.get("attack_path_tags", [])]
        vendors.append(
            CatalogVendor(
                slug=item["slug"],
                name=item["name"],
                breach_history=breaches,
                certs=list(item.get("certs", [])),
                mfa_support=MfaSupport(item.get("mfa_support", "unknown")),
                attack_path_tags=tags,
                confidence=float(item.get("confidence", 0.5)),
                catalog_version=version,
                notes=str(item.get("notes", "")),
            )
        )
    return vendors


def seed_catalog(session: Session, path: Path | None = None) -> int:
    repo = SqlCatalogRepo(session)
    count = 0
    for vendor in load_catalog_json(path):
        repo.upsert(vendor)
        count += 1
    return count


def bootstrap(url: str | None = None) -> int:
    create_all(url)
    factory = get_session_factory(url)
    with session_scope(url) as session:
        n = seed_catalog(session)
    return n


def main() -> None:
    n = bootstrap()
    print(f"seeded {n} catalog vendors into {get_settings().resolved_database_url()}")
    print(f"repo root: {repo_root()}")


if __name__ == "__main__":
    main()
