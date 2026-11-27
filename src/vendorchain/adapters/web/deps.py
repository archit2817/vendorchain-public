from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from vendorchain.domain.entities import User
from vendorchain.infrastructure.container import AppContainer, bootstrap_app, build_container
from vendorchain.infrastructure.db import get_session_factory
from vendorchain.infrastructure.settings import get_settings

_BOOTSTRAPPED = False


def ensure_bootstrap() -> None:
    global _BOOTSTRAPPED
    if not _BOOTSTRAPPED:
        bootstrap_app()
        _BOOTSTRAPPED = True


def get_db() -> Generator[Session, None, None]:
    ensure_bootstrap()
    factory = get_session_factory()
    session = factory()
    try:
        yield session
    finally:
        session.close()


def get_app(db: Session = Depends(get_db)) -> AppContainer:
    return build_container(db, get_settings())


def current_user(request: Request, app: AppContainer = Depends(get_app)) -> User:
    token = request.cookies.get("vc_session")
    user = app.auth.resolve_user(token)
    if not user:
        raise HTTPException(status_code=401, detail="Please sign in")
    return user


def optional_user(request: Request, app: AppContainer = Depends(get_app)) -> User | None:
    token = request.cookies.get("vc_session")
    return app.auth.resolve_user(token)


def web_root() -> Path:
    return Path(__file__).resolve().parent
