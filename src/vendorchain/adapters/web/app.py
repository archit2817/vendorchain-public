from __future__ import annotations

from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from vendorchain.adapters.web.api import router as api_router
from vendorchain.adapters.web.deps import ensure_bootstrap, optional_user, get_app
from vendorchain.infrastructure.container import AppContainer
from fastapi import Depends

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
TEMPLATES = ROOT / "templates"


def create_app() -> FastAPI:
    ensure_bootstrap()
    app = FastAPI(title="VendorChain", version="0.1.0")
    app.include_router(api_router)
    app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")

    @app.get("/")
    def landing(request: Request, user=Depends(optional_user)):
        if user:
            return RedirectResponse("/app", status_code=302)
        return FileResponse(TEMPLATES / "landing.html")

    @app.get("/login")
    def login_page(user=Depends(optional_user)):
        if user:
            return RedirectResponse("/app", status_code=302)
        return FileResponse(TEMPLATES / "auth.html")

    @app.get("/app")
    def app_page(user=Depends(optional_user)):
        if not user:
            return RedirectResponse("/login", status_code=302)
        return FileResponse(TEMPLATES / "app.html")

    @app.get("/health")
    def health(app_c: AppContainer = Depends(get_app)):
        return {"ok": True, "catalog": len(app_c.catalog.list_all())}

    return app


app = create_app()


def main() -> None:
    uvicorn.run(
        "vendorchain.adapters.web.app:app",
        host="0.0.0.0",
        port=8000,
        reload=False,
    )


if __name__ == "__main__":
    main()
