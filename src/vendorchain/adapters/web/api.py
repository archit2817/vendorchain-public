from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from vendorchain.adapters.web.deps import current_user, get_app
from vendorchain.application.csv_import import import_vendors_csv
from vendorchain.application.errors import AppError
from vendorchain.application.fixture_loader import apply_fixture_to_org, create_org_from_fixture
from vendorchain.domain.entities import ORG_DISPLAY_NAME, ORG_SINK_ID, User
from vendorchain.domain.enums import (
    AccessLevel,
    AssessmentKind,
    AttackPathTag,
    ControlType,
    DataClass,
    Role,
    RoleCategory,
)
from vendorchain.infrastructure.container import AppContainer

router = APIRouter(prefix="/api")


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower())
    # Trim after truncating so a cut at a hyphen can't leave "foo-" (rejected by the org service).
    return slug[:80].strip("-") or "my-business"


def _unique_slug(app: AppContainer, name: str) -> str:
    base = _slugify(name)
    slug = base
    n = 1
    while app.orgs.orgs.get_by_slug(slug):
        slug = f"{base}-{n}"
        n += 1
    return slug


class RegisterIn(BaseModel):
    email: str
    password: str = Field(min_length=10)
    # Optional: leave blank to skip and add the business later from the app.
    business_name: str | None = Field(default=None, max_length=200)
    industry: str = "other"
    data_criticality: float = 0.6


class LoginIn(BaseModel):
    email: str
    password: str


class OrgUpdateIn(BaseModel):
    # How bad a customer-data leak would be for this business (0-1).
    data_criticality: float = Field(ge=0.0, le=1.0)


class OrgIn(BaseModel):
    name: str
    slug: str | None = None  # derived from name when blank
    industry: str = "other"
    data_criticality: float = 0.6


class VendorIn(BaseModel):
    name: str
    role_category: str
    access_level: str
    data_classes: list[str] = []
    catalog_slug: str | None = None
    controls: list[str] = []


class EdgeIn(BaseModel):
    from_vendor_id: str
    to_vendor_id: str | None = None
    strength: float = 0.7
    attack_path_tag: str | None = None


class InviteIn(BaseModel):
    email: str
    role: str = "analyst"


class WhatIfIn(BaseModel):
    label: str = "Try a fix"
    vendor_id: str
    access_level: str
    controls: list[str] = []
    remove_edge_ids: list[str] = []


class FixtureIn(BaseModel):
    fixture: str
    mode: str = "new"  # new | replace
    org_id: str | None = None


class CsvImportIn(BaseModel):
    csv_text: str = Field(min_length=1)
    run_ranking: bool = True


def _err(e: Exception) -> HTTPException:
    if isinstance(e, AppError):
        return HTTPException(status_code=400, detail=str(e))
    return HTTPException(status_code=500, detail=str(e))


@router.post("/auth/register")
def register(body: RegisterIn, response: Response, app: AppContainer = Depends(get_app)):
    try:
        user = app.auth.register(body.email, body.password)
        session = app.auth.login(body.email, body.password)
        org = None
        name = (body.business_name or "").strip()
        if name:
            org = app.orgs.create_org(
                user.id,
                name,
                _unique_slug(app, name),
                industry=body.industry or "other",
                data_criticality=body.data_criticality,
            )
    except AppError as e:
        raise _err(e) from e
    response.set_cookie("vc_session", session.token, httponly=True, samesite="lax")
    return {
        "ok": True,
        "org_id": org.id if org else None,
        "org_name": org.name if org else None,
    }


@router.post("/auth/login")
def login(body: LoginIn, response: Response, app: AppContainer = Depends(get_app)):
    try:
        session = app.auth.login(body.email, body.password)
    except AppError as e:
        raise _err(e) from e
    response.set_cookie("vc_session", session.token, httponly=True, samesite="lax")
    return {"ok": True}


@router.post("/auth/logout")
def logout(request: Request, response: Response, app: AppContainer = Depends(get_app)):
    token = request.cookies.get("vc_session")
    if token:
        app.auth.logout(token)
    response.delete_cookie("vc_session")
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(current_user), app: AppContainer = Depends(get_app)):
    memberships = app.orgs.list_memberships_for_user(user.id)
    orgs = []
    for m in memberships:
        org = app.orgs.orgs.get_by_id(m.org_id)
        if org:
            orgs.append(
                {
                    "id": org.id,
                    "name": org.name,
                    "slug": org.slug,
                    "industry": org.industry,
                    "data_criticality": org.data_criticality,
                    "role": m.role.value,
                }
            )
    return {"email": user.email, "id": user.id, "orgs": orgs}


@router.post("/orgs")
def create_org(body: OrgIn, user: User = Depends(current_user), app: AppContainer = Depends(get_app)):
    try:
        slug = (body.slug or "").strip() or _unique_slug(app, body.name)
        org = app.orgs.create_org(
            user.id,
            body.name,
            slug,
            industry=body.industry,
            data_criticality=body.data_criticality,
        )
    except AppError as e:
        raise _err(e) from e
    return {"id": org.id, "name": org.name, "slug": org.slug}


@router.patch("/orgs/{org_id}")
def update_org(
    org_id: str,
    body: OrgUpdateIn,
    user: User = Depends(current_user),
    app: AppContainer = Depends(get_app),
):
    """Change the business's criticality and re-score so the saved ranking matches it."""
    try:
        org = app.orgs.update_org_profile(user.id, org_id, data_criticality=body.data_criticality)
        rescored = False
        if app.vendors.list_vendors(user.id, org_id):
            app.assessments.run_baseline(user.id, org_id)
            rescored = True
    except AppError as e:
        raise _err(e) from e
    return {"id": org.id, "data_criticality": org.data_criticality, "rescored": rescored}


@router.get("/orgs/{org_id}/summary")
def org_summary(org_id: str, user: User = Depends(current_user), app: AppContainer = Depends(get_app)):
    try:
        org = app.orgs.get_org(user.id, org_id)
        vendors = app.vendors.list_vendors(user.id, org_id)
        edges = app.vendors.list_edges(user.id, org_id)
        current = app.assessments.latest_baseline(user.id, org_id)
    except AppError as e:
        raise _err(e) from e
    top = None
    if current and current.scores:
        top = {"name": current.scores[0].vendor_name, "chain": current.scores[0].chain_risk}
    return {
        "org": {
            "id": org.id,
            "name": org.name,
            "industry": org.industry,
            "data_criticality": org.data_criticality,
        },
        "vendor_count": len(vendors),
        "edge_count": len(edges),
        "has_run": current is not None,
        "top": top,
    }


@router.get("/orgs/{org_id}/vendors")
def list_vendors(org_id: str, user: User = Depends(current_user), app: AppContainer = Depends(get_app)):
    try:
        vendors = app.vendors.list_vendors(user.id, org_id)
    except AppError as e:
        raise _err(e) from e
    return [
        {
            "id": v.id,
            "name": v.name,
            "role_category": v.role_category.value,
            "access_level": v.access_level.value,
            "data_classes": [d.value for d in v.data_classes],
            "controls": [c.value for c in v.controls],
            "unverified": v.unverified,
        }
        for v in vendors
    ]


@router.post("/orgs/{org_id}/vendors")
def add_vendor(
    org_id: str, body: VendorIn, user: User = Depends(current_user), app: AppContainer = Depends(get_app)
):
    try:
        v = app.vendors.add_vendor(
            user.id,
            org_id,
            name=body.name,
            role_category=RoleCategory(body.role_category),
            access_level=AccessLevel(body.access_level),
            data_classes=[DataClass(d) for d in body.data_classes],
            catalog_slug=body.catalog_slug,
            controls=[ControlType(c) for c in body.controls],
        )
    except AppError as e:
        raise _err(e) from e
    return {"id": v.id, "name": v.name}


@router.post("/orgs/{org_id}/vendors/import-csv")
def import_vendors(
    org_id: str,
    body: CsvImportIn,
    user: User = Depends(current_user),
    app: AppContainer = Depends(get_app),
):
    try:
        result = import_vendors_csv(
            actor_id=user.id,
            org_id=org_id,
            csv_text=body.csv_text,
            vendors_svc=app.vendors,
        )
        ranking = None
        if body.run_ranking:
            ranking = _run_out(app.assessments.run_baseline(user.id, org_id))
    except AppError as e:
        raise _err(e) from e
    return {
        "vendors_created": result.vendors_created,
        "edges_created": result.edges_created,
        "skipped": result.skipped,
        "warnings": result.warnings,
        "ranking": ranking,
    }


@router.delete("/orgs/{org_id}/vendors/{vendor_id}")
def delete_vendor(
    org_id: str, vendor_id: str, user: User = Depends(current_user), app: AppContainer = Depends(get_app)
):
    try:
        app.vendors.delete_vendor(user.id, org_id, vendor_id)
    except AppError as e:
        raise _err(e) from e
    return {"ok": True}


@router.delete("/orgs/{org_id}/vendors")
def clear_vendors(org_id: str, user: User = Depends(current_user), app: AppContainer = Depends(get_app)):
    try:
        result = app.vendors.clear_vendors(user.id, org_id)
    except AppError as e:
        raise _err(e) from e
    return {"ok": True, **result}


@router.get("/orgs/{org_id}/edges")
def list_edges(org_id: str, user: User = Depends(current_user), app: AppContainer = Depends(get_app)):
    try:
        vendors = {v.id: v.name for v in app.vendors.list_vendors(user.id, org_id)}
        edges = app.vendors.list_edges(user.id, org_id)
    except AppError as e:
        raise _err(e) from e
    return [
        {
            "id": e.id,
            "from_vendor_id": e.from_vendor_id,
            "from_name": vendors.get(e.from_vendor_id, "?"),
            "to_vendor_id": e.to_vendor_id,
            "to_name": vendors.get(e.to_vendor_id, "Your business") if e.to_vendor_id else "Your business",
            "strength": e.strength,
            "attack_path_tag": e.attack_path_tag.value if e.attack_path_tag else None,
        }
        for e in edges
    ]


@router.post("/orgs/{org_id}/edges")
def add_edge(org_id: str, body: EdgeIn, user: User = Depends(current_user), app: AppContainer = Depends(get_app)):
    try:
        e = app.vendors.add_edge(
            user.id,
            org_id,
            from_vendor_id=body.from_vendor_id,
            to_vendor_id=body.to_vendor_id,
            strength=body.strength,
            attack_path_tag=AttackPathTag(body.attack_path_tag) if body.attack_path_tag else None,
        )
    except AppError as e:
        raise _err(e) from e
    return {"id": e.id}


@router.delete("/orgs/{org_id}/edges/{edge_id}")
def delete_edge(
    org_id: str, edge_id: str, user: User = Depends(current_user), app: AppContainer = Depends(get_app)
):
    try:
        app.vendors.delete_edge(user.id, org_id, edge_id)
    except AppError as e:
        raise _err(e) from e
    return {"ok": True}


@router.post("/orgs/{org_id}/assess")
def assess(org_id: str, user: User = Depends(current_user), app: AppContainer = Depends(get_app)):
    try:
        run = app.assessments.run_baseline(user.id, org_id)
    except AppError as e:
        raise _err(e) from e
    return _run_out(run)


@router.get("/orgs/{org_id}/runs")
def list_runs(
    org_id: str,
    kind: AssessmentKind | None = None,
    user: User = Depends(current_user),
    app: AppContainer = Depends(get_app),
):
    """Recent runs, newest first; ?kind=baseline returns only real rankings."""
    try:
        runs = app.assessments.list_runs(user.id, org_id, limit=20, kind=kind)
    except AppError as e:
        raise _err(e) from e
    return [_run_out(r) for r in runs]


@router.post("/orgs/{org_id}/what-if")
def what_if(
    org_id: str, body: WhatIfIn, user: User = Depends(current_user), app: AppContainer = Depends(get_app)
):
    try:
        current = app.assessments.latest_baseline(user.id, org_id)
        parent = current.id if current else None
        run = app.scenarios.run_what_if(
            user.id,
            org_id,
            label=body.label,
            parent_run_id=parent,
            reduce_access={body.vendor_id: AccessLevel(body.access_level)},
            add_controls={body.vendor_id: [ControlType(c) for c in body.controls]}
            if body.controls
            else None,
            remove_edge_ids=body.remove_edge_ids,
        )
    except AppError as e:
        raise _err(e) from e
    return _run_out(run)


@router.get("/catalog")
def catalog(app: AppContainer = Depends(get_app), user: User = Depends(current_user)):
    return [
        {
            "slug": c.slug,
            "name": c.name,
            "mfa": c.mfa_support.value,
            "certs": c.certs,
            "breaches": len(c.breach_history),
            "confidence": c.confidence,
        }
        for c in app.catalog.list_all()
    ]


@router.post("/orgs/{org_id}/invite")
def invite(
    org_id: str, body: InviteIn, user: User = Depends(current_user), app: AppContainer = Depends(get_app)
):
    try:
        inv = app.orgs.invite_member(user.id, org_id, body.email, Role(body.role))
    except AppError as e:
        raise _err(e) from e
    return {"token": inv.token, "accepted": inv.accepted_at is not None}


@router.post("/fixtures")
def fixtures(body: FixtureIn, user: User = Depends(current_user), app: AppContainer = Depends(get_app)):
    try:
        if body.mode == "replace":
            if not body.org_id:
                raise HTTPException(400, "org_id required for replace")
            apply_fixture_to_org(
                actor_id=user.id,
                org_id=body.org_id,
                fixture_name=body.fixture,
                vendors_svc=app.vendors,
                catalog=app.catalog,
            )
            return {"org_id": body.org_id}
        org_id = create_org_from_fixture(
            actor_id=user.id,
            fixture_name=body.fixture,
            org_svc=app.orgs,
            vendors_svc=app.vendors,
            catalog=app.catalog,
        )
        return {"org_id": org_id}
    except AppError as e:
        raise _err(e) from e


def _path_names(path) -> str:
    # Runs saved before the rename store the org node as "ORG"; show the new label.
    return " → ".join(
        ORG_DISPLAY_NAME if n.vendor_id == ORG_SINK_ID else n.vendor_name for n in path.nodes
    )


def _rationale(text: str) -> str:
    return text.replace("Top path to ORG:", f"Top path into {ORG_DISPLAY_NAME.lower()}:").replace(
        " → ORG.", f" → {ORG_DISPLAY_NAME}."
    )


def _run_out(run) -> dict:
    action_map = {
        "remove": "Stop using / cut off",
        "limit": "Limit access",
        "watch": "Keep watching",
    }
    return {
        "id": run.id,
        "kind": run.kind.value,
        "label": run.scenario_label,
        "created_at": run.created_at.isoformat(),
        "scores": [
            {
                "vendor_id": s.vendor_id,
                "name": s.vendor_name,
                "access": round(s.access, 3),
                "weakness": round(s.weakness, 3),
                "damage": round(s.damage, 3),
                "alone": round(s.standalone_risk, 3),
                "chain": round(s.chain_risk, 3),
                "path": _path_names(s.top_paths[0]) if s.top_paths else "",
            }
            for s in run.scores
        ],
        "advice": [
            {
                "vendor": r.vendor_name,
                "action": r.action.value,
                "action_label": action_map.get(r.action.value, r.action.value),
                "why": _rationale(r.rationale),
            }
            for r in run.recommendations
        ],
    }
