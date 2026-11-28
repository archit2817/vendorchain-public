from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from vendorchain.application.fixture_loader import create_org_from_fixture, load_fixture_dict
from vendorchain.infrastructure.container import bootstrap_app, build_container
from vendorchain.infrastructure.db import get_session_factory, reset_engine


def evaluate(fixture_name: str, db_url: str, out_dir: Path) -> dict:
    reset_engine()
    bootstrap_app(db_url)
    session = get_session_factory(db_url)()
    app = build_container(session)
    try:
        email = "eval@vendorchain.local"
        password = "evaluation-password-1"
        existing = app.users.get_by_email(email)
        if existing:
            user = existing
        else:
            user = app.auth.register(email, password)
        org_id = create_org_from_fixture(
            actor_id=user.id,
            fixture_name=fixture_name,
            org_svc=app.orgs,
            vendors_svc=app.vendors,
            catalog=app.catalog,
            slug_suffix="eval",
            as_example=False,
        )
        run = app.assessments.run_baseline(user.id, org_id)
        raw = load_fixture_dict(fixture_name)
        ground = set(raw.get("ground_truth_high_chain", []))

        rows = []
        for i, s in enumerate(run.scores, start=1):
            alone_rank = sorted(run.scores, key=lambda x: x.standalone_risk, reverse=True)
            alone_pos = next(j for j, x in enumerate(alone_rank, start=1) if x.vendor_id == s.vendor_id)
            rows.append(
                {
                    "rank_chain": i,
                    "rank_alone": alone_pos,
                    "vendor": s.vendor_name,
                    "access": round(s.access, 4),
                    "weakness": round(s.weakness, 4),
                    "damage": round(s.damage, 4),
                    "standalone_risk": round(s.standalone_risk, 4),
                    "chain_risk": round(s.chain_risk, 4),
                    "delta": round(s.chain_risk - s.standalone_risk, 4),
                    "ground_truth": s.vendor_name in ground,
                    "top_path": " -> ".join(p.vendor_name for p in s.top_paths[0].nodes)
                    if s.top_paths
                    else "",
                }
            )

        out_dir.mkdir(parents=True, exist_ok=True)
        csv_path = out_dir / f"{Path(fixture_name).stem}_eval.csv"
        md_path = out_dir / f"{Path(fixture_name).stem}_eval.md"
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)

        top_k = 3
        hits = [r for r in rows if r["ground_truth"] and r["rank_chain"] <= top_k]
        md = [
            f"# Evaluation: {fixture_name}",
            "",
            f"- Vendors: {len(rows)}",
            f"- Ground-truth vendors in top-{top_k} by chain: {len(hits)}/{len(ground) or 0}",
            "",
            "| rank_chain | rank_alone | vendor | standalone | chain | delta | GT |",
            "|---:|---:|---|---:|---:|---:|:---:|",
        ]
        for r in rows:
            md.append(
                f"| {r['rank_chain']} | {r['rank_alone']} | {r['vendor']} | "
                f"{r['standalone_risk']} | {r['chain_risk']} | {r['delta']} | "
                f"{'Y' if r['ground_truth'] else ''} |"
            )
        md_path.write_text("\n".join(md) + "\n", encoding="utf-8")

        summary = {
            "fixture": fixture_name,
            "run_id": run.id,
            "ground_truth_top_k_hits": len(hits),
            "csv": str(csv_path),
            "md": str(md_path),
            "rows": rows,
        }
        (out_dir / f"{Path(fixture_name).stem}_eval.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8"
        )
        return summary
    finally:
        app.close()
        reset_engine()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="VendorChain SoK evaluation harness")
    parser.add_argument(
        "--fixture",
        action="append",
        default=[],
        help="fixture filename under data/fixtures (repeatable)",
    )
    parser.add_argument("--db", default="sqlite:///data/eval.db")
    parser.add_argument("--out", default="data/eval_out")
    args = parser.parse_args(argv)
    fixtures = args.fixture or [
        "restaurant.json", "target_2013.json", "target_2013_preincident.json"
    ]
    out = Path(args.out)
    all_summaries = []
    for fx in fixtures:
        summary = evaluate(fx, args.db, out)
        all_summaries.append(summary)
        print(f"{fx}: ground-truth top-3 hits={summary['ground_truth_top_k_hits']} -> {summary['md']}")
    if not all_summaries:
        sys.exit(1)


if __name__ == "__main__":
    main()
