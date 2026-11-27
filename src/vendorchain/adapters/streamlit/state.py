from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import streamlit as st
from sqlalchemy.orm import Session

from vendorchain.infrastructure.container import AppContainer, bootstrap_app, build_container
from vendorchain.infrastructure.db import get_session_factory
from vendorchain.infrastructure.settings import get_settings


def ensure_bootstrapped() -> None:
    if st.session_state.get("_vc_bootstrapped"):
        return
    bootstrap_app()
    st.session_state["_vc_bootstrapped"] = True


@contextmanager
def app_container() -> Iterator[AppContainer]:
    ensure_bootstrapped()
    factory = get_session_factory()
    session: Session = factory()
    container = build_container(session, get_settings())
    try:
        yield container
    finally:
        container.close()


def get_token() -> str | None:
    return st.session_state.get("session_token")


def set_token(token: str | None) -> None:
    if token:
        st.session_state["session_token"] = token
    elif "session_token" in st.session_state:
        del st.session_state["session_token"]


def get_active_org_id() -> str | None:
    return st.session_state.get("active_org_id")


def set_active_org_id(org_id: str | None) -> None:
    if org_id:
        st.session_state["active_org_id"] = org_id
    elif "active_org_id" in st.session_state:
        del st.session_state["active_org_id"]
