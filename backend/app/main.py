from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import analytics, approvals, auth, invoices, payments, policies, purchase_orders, settings as settings_api, vendors
from app.config import get_settings
from app.database import verify_schema


@asynccontextmanager
async def lifespan(app: FastAPI):
    verify_schema()
    yield


def create_app() -> FastAPI:
    cfg = get_settings()
    app = FastAPI(
        title="Keel AP — Autonomous Accounts Payable Department",
        version="1.0.0",
        description="End-to-end AI-powered Accounts Payable operations platform with LangGraph, pgvector RAG, and deterministic financial controls.",
        lifespan=lifespan,
    )

    origins = [o.strip() for o in cfg.cors_origins.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(auth.router)
    app.include_router(invoices.router)
    app.include_router(approvals.router)
    app.include_router(vendors.router)
    app.include_router(purchase_orders.router)
    app.include_router(payments.router)
    app.include_router(policies.router)
    app.include_router(analytics.router)
    app.include_router(settings_api.router)

    @app.get("/api/health")
    def health():
        return {"status": "ok", "service": "keel-ap-backend"}

    return app


app = create_app()
