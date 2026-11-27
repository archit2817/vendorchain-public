from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from vendorchain.application.assessment_service import AssessmentService, ScenarioService
from vendorchain.application.auth_service import AuthService
from vendorchain.application.org_service import OrgService
from vendorchain.application.vendor_service import VendorGraphService
from vendorchain.infrastructure.crypto import Argon2PasswordHasher
from vendorchain.infrastructure.db import SqlUnitOfWork, create_all, get_session_factory
from vendorchain.infrastructure.repos import (
    SqlAssessmentRepo,
    SqlAuditRepo,
    SqlCatalogRepo,
    SqlInviteRepo,
    SqlMembershipRepo,
    SqlOrgRepo,
    SqlSessionRepo,
    SqlUserRepo,
    SqlVendorGraphRepo,
)
from vendorchain.infrastructure.seed import seed_catalog
from vendorchain.infrastructure.settings import Settings, get_settings


@dataclass
class AppContainer:
    session: Session
    settings: Settings
    auth: AuthService
    orgs: OrgService
    vendors: VendorGraphService
    assessments: AssessmentService
    scenarios: ScenarioService
    catalog: SqlCatalogRepo
    audit: SqlAuditRepo
    users: SqlUserRepo

    def commit(self) -> None:
        self.session.commit()

    def close(self) -> None:
        self.session.close()


def build_container(session: Session, settings: Settings | None = None) -> AppContainer:
    settings = settings or get_settings()
    uow = SqlUnitOfWork(session)
    users = SqlUserRepo(session)
    sessions = SqlSessionRepo(session)
    orgs = SqlOrgRepo(session)
    memberships = SqlMembershipRepo(session)
    invites = SqlInviteRepo(session)
    catalog = SqlCatalogRepo(session)
    graph = SqlVendorGraphRepo(session)
    assessments = SqlAssessmentRepo(session)
    audit = SqlAuditRepo(session)
    hasher = Argon2PasswordHasher()

    auth = AuthService(users, sessions, hasher, uow, session_hours=settings.session_hours)
    org_svc = OrgService(orgs, memberships, invites, users, audit, uow)
    vendor_svc = VendorGraphService(orgs, memberships, graph, catalog, audit, uow)
    assessment_svc = AssessmentService(
        orgs, memberships, graph, catalog, assessments, audit, uow
    )
    scenario_svc = ScenarioService(assessment_svc)

    return AppContainer(
        session=session,
        settings=settings,
        auth=auth,
        orgs=org_svc,
        vendors=vendor_svc,
        assessments=assessment_svc,
        scenarios=scenario_svc,
        catalog=catalog,
        audit=audit,
        users=users,
    )


def bootstrap_app(url: str | None = None) -> None:
    create_all(url)
    factory = get_session_factory(url)
    session = factory()
    try:
        seed_catalog(session)
        session.commit()
    finally:
        session.close()
