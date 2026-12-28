from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles

from app.api.ratelimit import RateLimitMiddleware
from app.api.router import api_router
from app.core.config import settings

# Interactive API docs and the raw OpenAPI schema are development aids. Keep
# them off in production so the API surface is not advertised publicly
# (see docs/api.md).
app = FastAPI(
    title="ثانوية الحسين بولانوار التأهلية API",
    version="1.0.0",
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
    openapi_url=None if settings.is_production else "/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.backend_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Throttle high-risk public/authentication endpoints. Disabled by default so
# development and the hermetic test suite are never throttled; enable in
# production via `RATE_LIMIT_ENABLED`.
app.add_middleware(RateLimitMiddleware)

# Filter Host-header values. Only active when allowed hosts are configured
# (production); an empty list leaves local development unrestricted.
if settings.backend_trusted_hosts:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.backend_trusted_hosts)


@app.middleware("http")
async def secure_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    # Restrict what the browser may load/execute. Production-gated so local
    # development (and the 3D hero fetching cross-origin textures) is unchanged.
    if settings.is_production:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com; "
            "img-src 'self' data: https:; "
            "connect-src 'self' https:; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self'"
        )
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if settings.enable_hsts:
        # HSTS is only emitted when HTTPS is guaranteed (production).
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(api_router)

# Uploaded media served from the generated-filename store (no client paths).
# Educational documents are intentionally NOT mounted here: they live in the
# private Supabase bucket (or the local fallback for development) and are only
# reachable through the authenticated /api/materials/{id}/download route.
_UPLOADS_DIR = Path(__file__).resolve().parents[1] / "uploads" / "media"
_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/uploads/media", StaticFiles(directory=str(_UPLOADS_DIR)), name="uploads")
