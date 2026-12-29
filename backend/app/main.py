from __future__ import annotations

import hmac
from pathlib import Path
from typing import Any
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import build_api_router
from app.config import settings
from app.db.repository import AtlasRepository
from app.services.annotate_service import AnnotateService
from app.services.ask_service import AskService
from app.services.audit_service import AuditService
from app.services.data_lineage_service import DataLineageService
from app.services.drill_service import DrillService
from app.services.explain_service import ExplainService
from app.services.export_service import ExportService
from app.services.federation_service import FederationService
from app.services.git_evolution_service import GitEvolutionService
from app.services.git_impact_service import GitImpactService
from app.services.graph_service import GraphService
from app.services.impact_service import ImpactService
from app.services.index_service import IndexService
from app.services.report_export_service import ReportExportService
from app.services.settings_service import SettingsService
from app.services.source_service import SourceService
from app.services.tour_service import TourService
from app.services.wiki_service import WikiService


class TokenAuthMiddleware:
    """Pure ASGI middleware validating X-CodeAtlas-Token without buffering SSE streams."""

    def __init__(self, app: Any, auth_token: str) -> None:
        self.app = app
        self._expected_bytes = auth_token.encode("utf-8")

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "")
        path = scope.get("path", "")
        if method == "OPTIONS" or path == "/api/health" or not path.startswith("/api"):
            await self.app(scope, receive, send)
            return

        provided: bytes | None = None
        for key, value in scope.get("headers") or ():
            if key.lower() == b"x-codeatlas-token":
                provided = value
                break

        if provided is None or not hmac.compare_digest(provided, self._expected_bytes):
            body = b'{"detail":"Unauthorized"}'
            await send(
                {
                    "type": "http.response.start",
                    "status": 401,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode("ascii")),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return

        await self.app(scope, receive, send)


def create_app(db_path: Path | str | None = None, auth_token: str | None = None) -> FastAPI:
    app = FastAPI(
        title="CodeAtlas API",
        version="1.0.0",
        description="Complete Full-Stack Architecture Workbench: Implicit Framework Edges, State Machine Lineage, Multi-Repo Federation, Incremental Watch, Source Coach, Git Evolution & Offline HTML Reports",
    )

    effective_token = auth_token if auth_token is not None else settings.auth_token
    if effective_token:
        # Register BEFORE CORSMiddleware so CORS stays on the outer layer
        # (ensuring OPTIONS preflight bypasses auth and 401 responses carry CORS headers).
        app.add_middleware(TokenAuthMiddleware, auth_token=effective_token)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    repo = AtlasRepository(db_path or settings.resolved_db_path)
    settings_service = SettingsService(repo)
    source_service = SourceService()
    graph_service = GraphService(repo)
    impact_service = ImpactService(repo, graph_service)
    git_impact_service = GitImpactService(repo, graph_service, impact_service)
    git_evolution_service = GitEvolutionService(repo, graph_service)
    index_service = IndexService(repo, graph_service)
    explain_service = ExplainService(repo, source_service, impact_service, settings_service)
    annotate_service = AnnotateService(repo, source_service, settings_service)
    tour_service = TourService(repo, graph_service, settings_service)
    ask_service = AskService(repo, graph_service, source_service, explain_service, settings_service)
    audit_service = AuditService(repo, graph_service, source_service)
    data_lineage_service = DataLineageService(repo, graph_service)
    wiki_service = WikiService(
        repo,
        graph_service,
        tour_service,
        data_lineage_service,
        audit_service,
        explain_service,
        settings_service,
    )
    drill_service = DrillService(repo, tour_service, source_service, settings_service)
    export_service = ExportService(repo, graph_service, source_service, git_impact_service, audit_service)
    federation_service = FederationService(repo)
    report_export_service = ReportExportService(
        repo,
        wiki_service,
        tour_service,
        data_lineage_service,
        audit_service,
        git_evolution_service,
    )

    app.state.repo = repo
    app.state.settings_service = settings_service
    app.state.source_service = source_service
    app.state.graph_service = graph_service
    app.state.impact_service = impact_service
    app.state.git_impact_service = git_impact_service
    app.state.git_evolution_service = git_evolution_service
    app.state.index_service = index_service
    app.state.explain_service = explain_service
    app.state.annotate_service = annotate_service
    app.state.tour_service = tour_service
    app.state.ask_service = ask_service
    app.state.audit_service = audit_service
    app.state.data_lineage_service = data_lineage_service
    app.state.wiki_service = wiki_service
    app.state.drill_service = drill_service
    app.state.export_service = export_service
    app.state.federation_service = federation_service
    app.state.report_export_service = report_export_service
    app.state.llm_configured = settings_service.get_runtime_llm_config().is_configured

    app.include_router(build_api_router())
    return app


_default_app: FastAPI | None = None


def __getattr__(name: str) -> Any:
    global _default_app
    if name == "app":
        if _default_app is None:
            _default_app = create_app()
        return _default_app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
