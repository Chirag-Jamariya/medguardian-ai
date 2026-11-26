import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.db import get_engine
from app.ml.engine import get_bundle
from app.routers import auth, medications, model, patient, predictions, reports

log = logging.getLogger("medguardian")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    bundle = get_bundle()
    log.info("Loaded model %s (%d features)", bundle.version, len(bundle.features))
    yield


app = FastAPI(
    title="MedGuardian AI API",
    description="Patient-conditioned drug-drug interaction risk.",
    version="0.1.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def security_headers(request: Request, call_next):  # type: ignore[no-untyped-def]
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("X-Frame-Options", "DENY")
    if request.url.path not in ("/docs", "/redoc", "/openapi.json"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception) -> JSONResponse:
    log.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse({"detail": "An internal error occurred."}, status_code=500)


@app.get("/health", tags=["meta"])
def health() -> dict[str, str]:
    with get_engine().connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok", "model_version": get_bundle().version}


for r in (auth.router, patient.router, reports.router, medications.router, predictions.router, model.router):
    app.include_router(r)
