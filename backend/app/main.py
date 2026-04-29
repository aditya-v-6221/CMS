from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings

app = FastAPI(
    title=settings.APP_TITLE,
    version=settings.APP_VERSION,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ───────────────────────────────────────────────────────────────────
from app.routers import audit, auth, contracts, esign, search, templates, workflow

app.include_router(auth.router,       prefix="/auth",      tags=["auth"])
app.include_router(contracts.router,  prefix="/contracts", tags=["contracts"])
app.include_router(workflow.router,   prefix="/contracts", tags=["workflow"])
app.include_router(esign.router,      prefix="/esign",     tags=["esign"])
app.include_router(search.router,     prefix="/search",    tags=["search"])
app.include_router(audit.router,      prefix="/audit",     tags=["audit"])
app.include_router(templates.router,  prefix="/templates", tags=["templates"])


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok", "version": settings.APP_VERSION}
