"""initial schema

Revision ID: 001
Revises:
Create Date: 2026-11-22

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "organizations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("slug", sa.String(100), nullable=False),
        sa.Column("industry", sa.String(100)),
        sa.Column("data_criticality", sa.Float()),
        sa.Column("size_band", sa.String(50)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_organizations_slug", "organizations", ["slug"], unique=True)

    op.create_table(
        "catalog_vendors",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("slug", sa.String(100), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("breach_history", sa.JSON()),
        sa.Column("certs", sa.JSON()),
        sa.Column("mfa_support", sa.String(20)),
        sa.Column("attack_path_tags", sa.JSON()),
        sa.Column("confidence", sa.Float()),
        sa.Column("catalog_version", sa.String(20)),
        sa.Column("notes", sa.Text()),
    )
    op.create_index("ix_catalog_vendors_slug", "catalog_vendors", ["slug"], unique=True)

    op.create_table(
        "memberships",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("org_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE")),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE")),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("invited_by", sa.String(36)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("org_id", "user_id", name="uq_membership_org_user"),
    )
    op.create_index("ix_memberships_user_id", "memberships", ["user_id"])

    op.create_table(
        "invites",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("org_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE")),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("token", sa.String(64), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_invites_token", "invites", ["token"], unique=True)

    op.create_table(
        "sessions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE")),
        sa.Column("token", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_sessions_token", "sessions", ["token"], unique=True)

    op.create_table(
        "vendor_instances",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("org_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE")),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("role_category", sa.String(50), nullable=False),
        sa.Column("access_level", sa.String(50), nullable=False),
        sa.Column("data_classes", sa.JSON()),
        sa.Column("catalog_vendor_id", sa.String(36), sa.ForeignKey("catalog_vendors.id", ondelete="SET NULL")),
        sa.Column("controls", sa.JSON()),
        sa.Column("unverified", sa.Boolean()),
        sa.Column("notes", sa.Text()),
    )
    op.create_index("ix_vendors_org_id", "vendor_instances", ["org_id"])

    op.create_table(
        "trust_edges",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("org_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE")),
        sa.Column("from_vendor_id", sa.String(36), sa.ForeignKey("vendor_instances.id", ondelete="CASCADE")),
        sa.Column("to_vendor_id", sa.String(36), sa.ForeignKey("vendor_instances.id", ondelete="CASCADE")),
        sa.Column("strength", sa.Float()),
        sa.Column("edge_type", sa.String(50)),
        sa.Column("attack_path_tag", sa.String(50)),
    )
    op.create_index("ix_edges_org_id", "trust_edges", ["org_id"])

    op.create_table(
        "assessment_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("org_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE")),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("scoring_model_version", sa.String(20), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.Column("parent_run_id", sa.String(36)),
        sa.Column("scenario_label", sa.String(200)),
        sa.Column("meta_json", sa.JSON()),
        sa.Column("scores_json", sa.JSON()),
        sa.Column("recommendations_json", sa.JSON()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_runs_org_created", "assessment_runs", ["org_id", "created_at"])

    op.create_table(
        "audit_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("org_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE")),
        sa.Column("actor_id", sa.String(36), nullable=False),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("payload", sa.JSON()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    for table in (
        "audit_events",
        "assessment_runs",
        "trust_edges",
        "vendor_instances",
        "sessions",
        "invites",
        "memberships",
        "catalog_vendors",
        "organizations",
        "users",
    ):
        op.drop_table(table)
