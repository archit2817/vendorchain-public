from __future__ import annotations

import csv
import io
import json

import networkx as nx
import pandas as pd
import streamlit as st

from vendorchain.adapters.streamlit.state import (
    app_container,
    get_active_org_id,
    get_token,
    set_active_org_id,
    set_token,
)
from vendorchain.adapters.streamlit.styles import block, inject_styles
from vendorchain.application.errors import AppError
from vendorchain.application.fixture_loader import apply_fixture_to_org, create_org_from_fixture
from vendorchain.domain.entities import ORG_DISPLAY_NAME
from vendorchain.domain.enums import (
    AccessLevel,
    AttackPathTag,
    ControlType,
    DataClass,
    Role,
    RoleCategory,
)

st.set_page_config(
    page_title="VendorChain",
    page_icon="◆",
    layout="wide",
    initial_sidebar_state="expanded",
)

NAV = [
    ("Home", "overview"),
    ("Your companies", "vendors"),
    ("Who connects", "graph"),
    ("Your ranking", "results"),
    ("Try a fix", "whatif"),
    ("Your team", "team"),
    ("Known companies", "catalog"),
    ("Try an example", "demos"),
]


def _seen_intro() -> bool:
    return bool(st.session_state.get("seen_intro"))


def _mark_intro_seen() -> None:
    st.session_state["seen_intro"] = True


def render_intro() -> None:
    # Hero stays simple: brand, one promise, one CTA — details below.
    html(
        """
        <div class="vc-landing">
          <div class="vc-brand-mark vc-float">VendorChain</div>
          <h1 class="vc-headline">See which outside company could hurt your business most</h1>
          <p class="vc-sub">
            You already trust tools for payments, payroll, email, and IT help.
            If one of them gets hacked, the damage can reach you.
            We show you who to worry about first — in plain English.
          </p>
        </div>
        """
    )

    c1, c2, c3 = st.columns([1.15, 1, 1.4])
    with c1:
        if st.button("Get started — it’s free", type="primary", use_container_width=True):
            _mark_intro_seen()
            st.session_state["auth_mode"] = "register"
            st.rerun()
    with c2:
        if st.button("I already have an account", use_container_width=True):
            _mark_intro_seen()
            st.session_state["auth_mode"] = "login"
            st.rerun()
    html('<p class="vc-cta-note">No security background needed. Takes a few minutes.</p>')

    html(
        """
        <div class="vc-story">
          <h2>How it works</h2>
          <div class="vc-simple-steps">
            <div class="vc-simple-step">
              <div class="num">1</div>
              <strong>List who you use</strong>
              <p>Payments, payroll, email, website, IT support — the companies that help you run day to day.</p>
            </div>
            <div class="vc-simple-step">
              <div class="num">2</div>
              <strong>Say who can reach whom</strong>
              <p>For example: your IT person can reach the cash register system. That’s a connection.</p>
            </div>
            <div class="vc-simple-step">
              <div class="num">3</div>
              <strong>Get a clear ranking</strong>
              <p>We show who would hurt you most if hacked, and whether to cut access, limit it, or keep an eye on it.</p>
            </div>
          </div>
        </div>
        """
    )

    html(
        """
        <div class="vc-need">
          <h3>What you’ll tell us</h3>
          <p>Everyday business info — not technical jargon.</p>
          <ul>
            <li><strong>Company name</strong> <span>— like Toast, Gusto, or your local IT helper</span></li>
            <li><strong>What they do for you</strong> <span>— pay staff, take cards, fix computers, send email…</span></li>
            <li><strong>How much they can get into</strong> <span>— look only, change things, or full remote control</span></li>
            <li><strong>What customer or money info they see</strong> <span>— if any</span></li>
            <li><strong>Who they connect to</strong> <span>— optional, but this is where surprises show up</span></li>
          </ul>
          <div class="vc-reassure">
            <span class="vc-chip">Built for small businesses</span>
            <span class="vc-chip">Plain-English advice</span>
            <span class="vc-chip">Try a sample first</span>
          </div>
        </div>
        """
    )


def render_auth() -> None:
    html(
        """
        <div class="vc-hero">
          <div class="vc-kicker">Welcome</div>
          <h1 class="vc-brand" style="font-size:2.2rem;">Sign in to continue</h1>
          <p class="vc-lede">Create a free account to save your business and ranking.</p>
        </div>
        """
    )
    mode = st.session_state.get("auth_mode", "login")
    tab_login, tab_reg = st.tabs(["Log in", "Register"])

    with tab_login:
        if mode == "login":
            st.markdown("Welcome back.")
        email = st.text_input("Email", key="login_email")
        password = st.text_input("Password", type="password", key="login_password")
        if st.button("Log in", type="primary", key="btn_login"):
            with app_container() as app:
                try:
                    session = app.auth.login(email, password)
                    set_token(session.token)
                    st.rerun()
                except AppError as e:
                    st.error(str(e))

    with tab_reg:
        st.markdown("Password must be at least 10 characters.")
        email = st.text_input("Work email", key="reg_email")
        password = st.text_input("Password", type="password", key="reg_password")
        if st.button("Create account", type="primary", key="btn_reg"):
            with app_container() as app:
                try:
                    app.auth.register(email, password)
                    session = app.auth.login(email, password)
                    set_token(session.token)
                    st.success("Account created — next, create or join an organization.")
                    st.rerun()
                except AppError as e:
                    st.error(str(e))

    if st.button("← Back to home"):
        st.session_state["seen_intro"] = False
        st.rerun()


def _setup_org_gate(app, user) -> str | None:
    """If user has no org, force a setup screen. Returns active org id or None."""
    memberships = app.orgs.list_memberships_for_user(user.id)
    active = get_active_org_id()

    if not memberships:
        html(
            """
            <div class="vc-hero">
              <div class="vc-kicker">Almost there</div>
              <h1 class="vc-brand" style="font-size:2.2rem;">Tell us about your business</h1>
              <p class="vc-lede">
                This is the shop or company you’re protecting. You can invite teammates later.
              </p>
            </div>
            """
        )
        name = st.text_input("Business name", placeholder="River Bend Bistro")
        slug = st.text_input(
            "Short web-safe id",
            placeholder="river-bend-bistro",
            help="Lowercase letters and hyphens only — used behind the scenes.",
        )
        industry = st.selectbox(
            "What kind of business?",
            ["restaurant", "retail", "saas", "healthcare", "finance", "other"],
        )
        crit = st.slider(
            "If customer or money info leaked, how bad would it be?",
            0.0,
            1.0,
            0.6,
            0.05,
            help="Slide right if a leak would really hurt customers or the business.",
        )
        c1, c2 = st.columns(2)
        with c1:
            if st.button("Create organization", type="primary"):
                try:
                    org = app.orgs.create_org(
                        user.id, name, slug, industry=industry, data_criticality=crit
                    )
                    set_active_org_id(org.id)
                    st.rerun()
                except AppError as e:
                    st.error(str(e))
        with c2:
            st.markdown("#### Or accept an invite")
            tok = st.text_input("Invite token")
            if st.button("Join with token"):
                try:
                    m = app.orgs.accept_invite(user.id, tok.strip())
                    set_active_org_id(m.org_id)
                    st.rerun()
                except AppError as e:
                    st.error(str(e))

        st.divider()
        st.markdown("#### Prefer a quick example?")
        st.caption("We’ll fill in a sample business so you can see the ranking right away.")
        d1, d2 = st.columns(2)
        with d1:
            if st.button("Sample restaurant"):
                try:
                    oid = create_org_from_fixture(
                        actor_id=user.id,
                        fixture_name="restaurant.json",
                        org_svc=app.orgs,
                        vendors_svc=app.vendors,
                        catalog=app.catalog,
                    )
                    set_active_org_id(oid)
                    st.rerun()
                except AppError as e:
                    st.error(str(e))
        with d2:
            if st.button("Famous retail breach example"):
                try:
                    oid = create_org_from_fixture(
                        actor_id=user.id,
                        fixture_name="target_2013.json",
                        org_svc=app.orgs,
                        vendors_svc=app.vendors,
                        catalog=app.catalog,
                    )
                    set_active_org_id(oid)
                    st.rerun()
                except AppError as e:
                    st.error(str(e))
        return None

    # Has memberships — sidebar org switcher handled elsewhere; ensure active
    org_ids = [m.org_id for m in memberships]
    if active not in org_ids:
        set_active_org_id(org_ids[0])
        active = org_ids[0]
    return active


def render_sidebar(app, user, org_id: str) -> str:
    st.sidebar.markdown("### VendorChain")
    st.sidebar.caption(user.email)
    if st.sidebar.button("Log out", use_container_width=True):
        token = get_token()
        if token:
            app.auth.logout(token)
        set_token(None)
        set_active_org_id(None)
        st.rerun()

    memberships = app.orgs.list_memberships_for_user(user.id)
    labels: dict[str, str] = {}
    for m in memberships:
        org = app.orgs.orgs.get_by_id(m.org_id)
        if org:
            labels[f"{org.name}"] = org.id
    keys = list(labels.keys())
    idx = 0
    if org_id:
        for i, k in enumerate(keys):
            if labels[k] == org_id:
                idx = i
                break
    choice = st.sidebar.selectbox("Your business", keys, index=idx)
    selected = labels[choice]
    if selected != org_id:
        set_active_org_id(selected)
        st.rerun()

    with st.sidebar.expander("Add another business"):
        name = st.text_input("Name", key="sb_org_name")
        slug = st.text_input("Short id", key="sb_org_slug")
        if st.button("Create", key="sb_create_org"):
            try:
                org = app.orgs.create_org(user.id, name, slug)
                set_active_org_id(org.id)
                st.rerun()
            except AppError as e:
                st.error(str(e))

    st.sidebar.markdown("---")
    page_labels = [p[0] for p in NAV]
    page = st.sidebar.radio("Go to", page_labels, label_visibility="collapsed")
    st.session_state["nav"] = dict(NAV)[page]

    vendors = app.vendors.list_vendors(user.id, selected)
    edges = app.vendors.list_edges(user.id, selected)
    current = app.assessments.latest_baseline(user.id, selected)
    st.sidebar.markdown("#### Your checklist")
    st.sidebar.write(("✓" if vendors else "○") + " Listed your companies")
    st.sidebar.write(("✓" if edges else "○") + " Mapped connections")
    st.sidebar.write(("✓" if current else "○") + " Saw your ranking")
    return selected


def page_overview(app, user, org_id: str) -> None:
    org = app.orgs.get_org(user.id, org_id)
    vendors = app.vendors.list_vendors(user.id, org_id)
    edges = app.vendors.list_edges(user.id, org_id)
    current = app.assessments.latest_baseline(user.id, org_id)

    html(
        f"""
        <div class="vc-hero">
          <div class="vc-kicker">{org.industry}</div>
          <h1 class="vc-brand" style="font-size:2.35rem;">{org.name}</h1>
          <p class="vc-lede">
            Follow the checklist on the left. When you’re done, you’ll see which outside
            company would hurt you most if it got hacked.
          </p>
        </div>
        """
    )

    top = "—"
    if current and current.scores:
        s = current.scores[0]
        top = s.vendor_name

    html(
        f"""
        <div class="vc-metric-row">
          <div class="vc-metric"><div class="lbl">Companies</div><div class="val">{len(vendors)}</div></div>
          <div class="vc-metric"><div class="lbl">Connections</div><div class="val">{len(edges)}</div></div>
          <div class="vc-metric"><div class="lbl">Rankings run</div><div class="val">{len(app.assessments.list_runs(user.id, org_id))}</div></div>
          <div class="vc-metric"><div class="lbl">Top worry</div><div class="val" style="font-size:1.1rem;padding-top:0.4rem;">{top}</div></div>
        </div>
        """
    )

    if not vendors:
        html(
            """
            <div class="vc-banner">
              <strong>Next:</strong> open <em>Your companies</em> and list who you use —
              or pick <em>Try an example</em> to see a finished ranking.
            </div>
            """
        )
    elif not edges:
        html(
            """
            <div class="vc-banner">
              <strong>Next:</strong> open <em>Who connects</em> and mark who can reach
              whom (and your business).
            </div>
            """
        )
    elif current is None:
        html(
            """
            <div class="vc-banner">
              <strong>Next:</strong> open <em>Your ranking</em> and press the big button
              to see results.
            </div>
            """
        )
    else:
        html(
            """
            <div class="vc-banner">
              You’re set. Review <em>Your ranking</em>, then use <em>Try a fix</em>
              to see if cutting access lowers the risk.
            </div>
            """
        )

    html(
        """
        <div class="vc-panel">
          <h3>Keep it simple</h3>
          <p>
            Think about real tools you pay for. Who has the keys? Who can see customer
            names or card info? Who can log into your systems remotely?
          </p>
        </div>
        """
    )


def page_vendors(app, user, org_id: str) -> None:
    html(
        """
        <div class="vc-hero">
          <div class="vc-kicker">Step 1</div>
          <h1 class="vc-brand" style="font-size:2.15rem;">Your companies</h1>
          <p class="vc-lede">
            Add each outside company you rely on. If you see them in our known list,
            pick the match — it helps us judge how often that company gets breached.
          </p>
        </div>
        """
    )
    vendors = app.vendors.list_vendors(user.id, org_id)
    if vendors:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Name": v.name,
                        "Role": v.role_category.value,
                        "Access": v.access_level.value,
                        "Data": ", ".join(d.value for d in v.data_classes) or "—",
                        "Controls": ", ".join(c.value for c in v.controls) or "—",
                        "Unverified": "yes" if v.unverified else "no",
                    }
                    for v in vendors
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )
    else:
        html('<div class="vc-banner">No vendors yet — add your first one below.</div>')

    with st.expander("Add a company", expanded=not vendors):
        name = st.text_input("Company name", placeholder="Local IT helper")
        catalog = app.catalog.list_all()
        slug_opts = ["(not in our list)"] + [f"{c.name}" for c in catalog]
        slug_map = {f"{c.name}": c.slug for c in catalog}
        pick = st.selectbox("Match a known company (optional)", slug_opts)
        c1, c2 = st.columns(2)
        with c1:
            role = st.selectbox(
                "What do they do for you?",
                [r.value for r in RoleCategory],
                format_func=lambda x: x.replace("_", " "),
            )
            access = st.selectbox(
                "How much can they get into?",
                [a.value for a in AccessLevel],
                index=list(AccessLevel).index(AccessLevel.READ),
                format_func=lambda x: {
                    "none": "Nothing",
                    "read": "Look only",
                    "write": "Change things",
                    "admin": "Full admin",
                    "remote_admin": "Remote control of systems",
                }.get(x, x),
            )
        with c2:
            data = st.multiselect(
                "What info can they see?",
                [d.value for d in DataClass],
                format_func=lambda x: {
                    "public": "Public info",
                    "internal": "Internal business info",
                    "pii": "Personal customer info",
                    "financial": "Money / payments",
                    "credentials": "Passwords / logins",
                    "customer": "Customer records",
                }.get(x, x),
            )
            controls = st.multiselect(
                "Extra protections you already use (optional)",
                [c.value for c in ControlType],
                format_func=lambda x: x.replace("_", " "),
            )
        if st.button("Add company", type="primary"):
            try:
                app.vendors.add_vendor(
                    user.id,
                    org_id,
                    name=name,
                    role_category=RoleCategory(role),
                    access_level=AccessLevel(access),
                    data_classes=[DataClass(d) for d in data],
                    catalog_slug=slug_map.get(pick),
                    controls=[ControlType(c) for c in controls],
                )
                st.rerun()
            except AppError as e:
                st.error(str(e))

    if vendors:
        with st.expander("Edit or remove"):
            vid = st.selectbox(
                "Select vendor",
                [v.id for v in vendors],
                format_func=lambda i: next(v.name for v in vendors if v.id == i),
            )
            v = next(x for x in vendors if x.id == vid)
            access = st.selectbox(
                "Access level",
                [a.value for a in AccessLevel],
                index=[a.value for a in AccessLevel].index(v.access_level.value),
                key="edit_access",
            )
            controls = st.multiselect(
                "Controls",
                [c.value for c in ControlType],
                default=[c.value for c in v.controls],
                key="edit_controls",
            )
            b1, b2 = st.columns(2)
            if b1.button("Save changes", type="primary"):
                v.access_level = AccessLevel(access)
                v.controls = [ControlType(c) for c in controls]
                try:
                    app.vendors.update_vendor(user.id, org_id, v)
                    st.rerun()
                except AppError as e:
                    st.error(str(e))
            if b2.button("Delete vendor"):
                try:
                    app.vendors.delete_vendor(user.id, org_id, vid)
                    st.rerun()
                except AppError as e:
                    st.error(str(e))


def page_graph(app, user, org_id: str) -> None:
    html(
        """
        <div class="vc-hero">
          <div class="vc-kicker">Step 2</div>
          <h1 class="vc-brand" style="font-size:2.15rem;">Who can reach whom</h1>
          <p class="vc-lede">
            If company A gets hacked, could it get into company B — or into your business?
            Point “To” at <strong>ORG</strong> when they can reach you directly.
          </p>
        </div>
        """
    )
    vendors = app.vendors.list_vendors(user.id, org_id)
    edges = app.vendors.list_edges(user.id, org_id)
    by_id = {v.id: v.name for v in vendors}

    if not vendors:
        st.info("Add vendors before drawing trust links.")
        return

    if edges:
        rows = []
        for e in edges:
            rows.append(
                {
                    "From": by_id.get(e.from_vendor_id, "?"),
                    "To": by_id.get(e.to_vendor_id, ORG_DISPLAY_NAME) if e.to_vendor_id else ORG_DISPLAY_NAME,
                    "Strength": e.strength,
                    "Attack path": e.attack_path_tag.value if e.attack_path_tag else "—",
                }
            )
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

        g = nx.DiGraph()
        g.add_node(ORG_DISPLAY_NAME)
        for v in vendors:
            g.add_node(v.name)
        for e in edges:
            src = by_id.get(e.from_vendor_id, e.from_vendor_id)
            dst = by_id.get(e.to_vendor_id, ORG_DISPLAY_NAME) if e.to_vendor_id else ORG_DISPLAY_NAME
            g.add_edge(src, dst)
        st.caption("Connectivity (text map): " + " · ".join(f"{u}→{v}" for u, v in g.edges()))
    else:
        html('<div class="vc-banner">No connections yet — add at least one path into your business (ORG).</div>')

    with st.expander("Add a connection", expanded=not edges):
        frm = st.selectbox("From this company", vendors, format_func=lambda v: v.name, key="edge_from")
        to_opts = [("ORG (your business)", None)] + [
            (v.name, v.id) for v in vendors if v.id != frm.id
        ]
        to_label = st.selectbox("Can reach", [t[0] for t in to_opts], key="edge_to")
        to_id = dict(to_opts)[to_label]
        strength = st.slider("How strong is that access?", 0.0, 1.0, 0.7, 0.05)
        tag = st.selectbox(
            "How might they get in? (optional)",
            ["(skip)"] + [t.value for t in AttackPathTag],
        )
        if st.button("Save connection", type="primary"):
            try:
                app.vendors.add_edge(
                    user.id,
                    org_id,
                    from_vendor_id=frm.id,
                    to_vendor_id=to_id,
                    strength=strength,
                    attack_path_tag=None if tag == "(skip)" else AttackPathTag(tag),
                )
                st.rerun()
            except AppError as e:
                st.error(str(e))

    if edges:
        with st.expander("Remove a connection"):
            eid = st.selectbox(
                "Connection",
                edges,
                format_func=lambda e: (
                    f"{by_id.get(e.from_vendor_id)} → "
                    f"{by_id.get(e.to_vendor_id, 'ORG') if e.to_vendor_id else 'ORG'}"
                ),
            )
            if st.button("Delete connection"):
                app.vendors.delete_edge(user.id, org_id, eid.id)
                st.rerun()


def _action_label(action: str) -> str:
    return {"remove": "Stop using / cut off", "limit": "Limit access", "watch": "Keep watching"}.get(
        action, action
    )


def page_results(app, user, org_id: str) -> None:
    html(
        """
        <div class="vc-hero">
          <div class="vc-kicker">Step 3</div>
          <h1 class="vc-brand" style="font-size:2.15rem;">Your ranking</h1>
          <p class="vc-lede">
            Higher on the list = bigger problem if that company gets hacked.
            “Through connections” can be worse than looking at them alone.
          </p>
        </div>
        """
    )

    if st.button("Show my ranking", type="primary"):
        try:
            run = app.assessments.run_baseline(user.id, org_id)
            st.session_state["last_run_id"] = run.id
            st.success("Here’s your ranking.")
        except AppError as e:
            st.error(str(e))

    runs = app.assessments.list_runs(user.id, org_id)
    if not runs:
        html('<div class="vc-banner">Add companies and connections first, then press the button above.</div>')
        return

    labels = {
        f"{r.created_at:%Y-%m-%d %H:%M} · "
        + ("fix" if r.kind.value == "what_if" else "full ranking")
        + (f" · {r.scenario_label}" if r.scenario_label else ""): r.id
        for r in runs
    }
    pick = st.selectbox("Saved results", list(labels.keys()))
    run = next(r for r in runs if r.id == labels[pick])

    df = pd.DataFrame(
        [
            {
                "#": i,
                "Company": s.vendor_name,
                "Hurt if hacked": round(s.damage, 2),
                "Alone": round(s.standalone_risk, 2),
                "Through connections": round(s.chain_risk, 2),
                "How they reach you": " → ".join(p.vendor_name for p in s.top_paths[0].nodes)
                if s.top_paths
                else "—",
            }
            for i, s in enumerate(run.scores, start=1)
        ]
    )
    st.dataframe(df, use_container_width=True, hide_index=True)

    with st.expander("Show more detail (for curious readers)"):
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Company": s.vendor_name,
                        "How deep access": round(s.access, 3),
                        "How soft they look": round(s.weakness, 3),
                        "Damage": round(s.damage, 3),
                    }
                    for s in run.scores
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )

    st.markdown("#### What you should do")
    for rec in run.recommendations:
        html(
            f"""
            <div class="vc-panel">
              <div class="vc-action {rec.action.value}">{_action_label(rec.action.value)}</div>
              <h3 style="margin-top:0.35rem;">{rec.vendor_name}</h3>
              <p>{rec.rationale}</p>
            </div>
            """
        )


def page_whatif(app, user, org_id: str) -> None:
    html(
        """
        <div class="vc-hero">
          <div class="vc-kicker">Optional</div>
          <h1 class="vc-brand" style="font-size:2.15rem;">Try a fix</h1>
          <p class="vc-lede">
            Pretend you cut someone’s access or turned on extra protections.
            We’ll show whether your ranking gets safer — without changing your saved list.
          </p>
        </div>
        """
    )
    vendors = app.vendors.list_vendors(user.id, org_id)
    edges = app.vendors.list_edges(user.id, org_id)
    if not vendors:
        st.info("Add vendors first.")
        return

    label = st.text_input("Scenario name", value="Limit remote admin")
    v = st.selectbox("Vendor to change", vendors, format_func=lambda x: x.name)
    new_access = st.selectbox("Reduce access to", [a.value for a in AccessLevel])
    controls = st.multiselect("Add controls", [c.value for c in ControlType])
    by_id = {x.id: x.name for x in vendors}
    drop_edges = st.multiselect(
        "Remove trust links for this scenario",
        edges,
        format_func=lambda e: (
            f"{by_id.get(e.from_vendor_id)} → "
            f"{by_id.get(e.to_vendor_id, 'ORG') if e.to_vendor_id else 'ORG'}"
        ),
    )
    runs = app.assessments.list_runs(user.id, org_id)
    parent = runs[0].id if runs else None

    if st.button("Recalculate", type="primary"):
        try:
            run = app.scenarios.run_what_if(
                user.id,
                org_id,
                label=label,
                parent_run_id=parent,
                reduce_access={v.id: AccessLevel(new_access)},
                add_controls={v.id: [ControlType(c) for c in controls]} if controls else None,
                remove_edge_ids=[e.id for e in drop_edges],
            )
            st.success("What-if assessment saved — also available under Results.")
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Vendor": s.vendor_name,
                            "Chain": round(s.chain_risk, 3),
                            "Alone": round(s.standalone_risk, 3),
                        }
                        for s in run.scores
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )
        except AppError as e:
            st.error(str(e))


def page_team(app, user, org_id: str) -> None:
    html(
        """
        <div class="vc-hero">
          <div class="vc-kicker">People</div>
          <h1 class="vc-brand" style="font-size:2.15rem;">Your team</h1>
          <p class="vc-lede">Invite a partner or helper so they can view or update the same business.</p>
        </div>
        """
    )
    members = app.orgs.list_members(user.id, org_id)
    rows = []
    for m in members:
        u = app.users.get_by_id(m.user_id)
        rows.append(
            {"Email": u.email if u else m.user_id, "Role": m.role.value, "User id": m.user_id}
        )
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    st.markdown("#### Invite")
    email = st.text_input("Email")
    role = st.selectbox("Role", [Role.ANALYST.value, Role.VIEWER.value])
    if st.button("Invite / add", type="primary"):
        try:
            invite = app.orgs.invite_member(user.id, org_id, email, Role(role))
            if invite.accepted_at:
                st.success("Existing user added to this organization.")
            else:
                st.success(f"Invite created. Share this token: `{invite.token}`")
        except AppError as e:
            st.error(str(e))


def page_catalog(app, user, org_id: str) -> None:
    html(
        """
        <div class="vc-hero">
          <div class="vc-kicker">Reference</div>
          <h1 class="vc-brand" style="font-size:2.15rem;">Known companies</h1>
          <p class="vc-lede">
            A short list of common tools we’ve already researched. Matching one when you
            add a company helps us judge past problems and login safety.
          </p>
        </div>
        """
    )
    cats = app.catalog.list_all()
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Name": c.name,
                    "Slug": c.slug,
                    "MFA": c.mfa_support.value,
                    "Certs": ", ".join(c.certs) or "—",
                    "Confidence": c.confidence,
                    "Breaches": len(c.breach_history),
                    "Tags": ", ".join(t.value for t in c.attack_path_tags) or "—",
                }
                for c in cats
            ]
        ),
        use_container_width=True,
        hide_index=True,
    )


def page_demos(app, user, org_id: str) -> None:
    html(
        """
        <div class="vc-hero">
          <div class="vc-kicker">Examples</div>
          <h1 class="vc-brand" style="font-size:2.15rem;">Try a sample business</h1>
          <p class="vc-lede">
            Load a ready-made story to see how the ranking works — then come back and
            enter your own companies.
          </p>
        </div>
        """
    )
    fixture_labels = {
        "A small restaurant": "restaurant.json",
        "A retail store breach story": "target_2013.json",
    }
    pick = st.selectbox("Which example?", list(fixture_labels.keys()))
    fixture = fixture_labels[pick]
    c1, c2 = st.columns(2)
    if c1.button("Open as a new business", type="primary"):
        try:
            new_id = create_org_from_fixture(
                actor_id=user.id,
                fixture_name=fixture,
                org_svc=app.orgs,
                vendors_svc=app.vendors,
                catalog=app.catalog,
            )
            set_active_org_id(new_id)
            st.success("Example loaded — go to Your ranking.")
            st.rerun()
        except AppError as e:
            st.error(str(e))
    if c2.button("Replace this business’s list"):
        try:
            apply_fixture_to_org(
                actor_id=user.id,
                org_id=org_id,
                fixture_name=fixture,
                vendors_svc=app.vendors,
                catalog=app.catalog,
            )
            st.success("List replaced with the example.")
            st.rerun()
        except AppError as e:
            st.error(str(e))

    vendors = app.vendors.list_vendors(user.id, org_id)
    st.download_button(
        "Export vendors JSON",
        data=json.dumps(
            {
                "vendors": [
                    {
                        "name": v.name,
                        "role_category": v.role_category.value,
                        "access_level": v.access_level.value,
                        "data_classes": [d.value for d in v.data_classes],
                        "controls": [c.value for c in v.controls],
                        "unverified": v.unverified,
                    }
                    for v in vendors
                ]
            },
            indent=2,
        ),
        file_name="vendors_export.json",
        mime="application/json",
    )

    st.markdown("#### Import vendors CSV")
    st.caption("Columns: name, role_category, access_level, data_classes (pipe-separated), catalog_slug")
    upload = st.file_uploader("CSV file", type=["csv"])
    if upload and st.button("Import CSV", type="primary"):
        try:
            text = upload.getvalue().decode("utf-8")
            reader = csv.DictReader(io.StringIO(text))
            count = 0
            for row in reader:
                classes = [
                    DataClass(x.strip())
                    for x in (row.get("data_classes") or "").split("|")
                    if x.strip()
                ]
                slug = (row.get("catalog_slug") or "").strip() or None
                app.vendors.add_vendor(
                    user.id,
                    org_id,
                    name=row["name"].strip(),
                    role_category=RoleCategory(row["role_category"].strip()),
                    access_level=AccessLevel(row["access_level"].strip()),
                    data_classes=classes,
                    catalog_slug=slug,
                )
                count += 1
            st.success(f"Imported {count} vendors")
            st.rerun()
        except Exception as e:  # noqa: BLE001
            st.error(str(e))


def main() -> None:
    inject_styles()

    token = get_token()
    if not token:
        if not _seen_intro():
            render_intro()
        else:
            render_auth()
        return

    with app_container() as app:
        user = app.auth.resolve_user(token)
        if not user:
            set_token(None)
            st.warning("Session expired.")
            render_auth()
            return

        org_id = _setup_org_gate(app, user)
        if not org_id:
            return

        org_id = render_sidebar(app, user, org_id)
        nav = st.session_state.get("nav", "overview")
        pages = {
            "overview": page_overview,
            "vendors": page_vendors,
            "graph": page_graph,
            "results": page_results,
            "whatif": page_whatif,
            "team": page_team,
            "catalog": page_catalog,
            "demos": page_demos,
        }
        pages[nav](app, user, org_id)


if __name__ == "__main__":
    main()
