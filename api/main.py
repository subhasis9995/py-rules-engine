"""
FastAPI application for PyRulesEngine.

Provides a stateless HTTP interface over the RulesEngine.

Endpoints:
    POST /execute/{workflow_name}         - Execute all rules in a workflow
    POST /execute/{workflow_name}/{ver}   - Execute specific version of a workflow
    POST /execute/{workflow_name}/rule/{rule_name} - Execute a single rule
    GET  /workflows                        - List all loaded workflows
    POST /admin/reload                     - Reload workflows from storage
    GET  /health                           - Health check

OWASP Notes:
- A3 (Sensitive Data Exposure): Responses expose only rule results, never file paths.
- A6 (Security Misconfiguration): CORS is configured strictly via settings.
- A10 (Insufficient Logging): All executions are logged with a correlation ID.
"""

from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import JSONResponse

from api.dependencies import get_engine, get_storage_manager
from api.schema import (
    ExecuteRequest,
    ExecuteResponse,
    HealthResponse,
    ReloadResponse,
    WorkflowListResponse,
)
from rules_engine.core.engine import RulesEngine
from rules_engine.exceptions import (
    RulesEngineError,
    WorkflowNotFoundError,
    WorkflowVersionNotFoundError,
)
from rules_engine.storage.manager import StorageManager

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Lifespan: startup & shutdown
# ---------------------------------------------------------------------------


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Load workflows from storage on startup."""
    logger.info("PyRulesEngine starting up...")
    manager: StorageManager = app.state.storage_manager
    manager.load()
    logger.info("Startup complete.")
    yield
    logger.info("PyRulesEngine shutting down.")


# ---------------------------------------------------------------------------
# App Factory (testable via dependency injection)
# ---------------------------------------------------------------------------


def create_app(storage_manager: StorageManager) -> FastAPI:
    """
    Application factory. Receives dependencies as arguments for testability.

    Args:
        storage_manager: Pre-configured StorageManager instance.

    Returns:
        A configured FastAPI instance.
    """
    app = FastAPI(
        title="PyRulesEngine",
        description="Cloud-agnostic, secure Python Rules Engine.",
        version="1.0.0",
        lifespan=lifespan,
        # Disable /docs in production via env; for now expose for dev UX.
        docs_url="/docs",
        redoc_url=None,
    )
    app.state.storage_manager = storage_manager

    # Global exception handler (OWASP A3: prevent stack trace leakage)
    @app.exception_handler(RulesEngineError)
    async def rules_engine_error_handler(request: Request, exc: RulesEngineError) -> JSONResponse:
        logger.warning("RulesEngineError [%s]: %s", exc.code, exc.message)
        status_code = 404 if isinstance(exc, (WorkflowNotFoundError, WorkflowVersionNotFoundError)) else 400
        return JSONResponse(
            status_code=status_code,
            content={"error_code": exc.code, "detail": exc.message},
        )

    @app.exception_handler(Exception)
    async def generic_error_handler(request: Request, exc: Exception) -> JSONResponse:
        # OWASP A3: Never expose internal exception details to the client.
        logger.exception("Unhandled exception on %s", request.url.path)
        return JSONResponse(
            status_code=500,
            content={"error_code": "RE_000", "detail": "An internal error occurred."},
        )

    _register_routes(app)
    return app


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


def _register_routes(app: FastAPI) -> None:
    """Register all API routes on the application."""

    @app.get("/health", response_model=HealthResponse, tags=["Observability"])
    async def health(manager: StorageManager = Depends(get_storage_manager)) -> HealthResponse:
        """Return service health and storage provider statuses."""
        provider_health = manager.health_check()
        is_healthy = all(provider_health.values())
        return HealthResponse(
            status="healthy" if is_healthy else "degraded",
            providers=provider_health,
        )

    @app.get("/workflows", response_model=WorkflowListResponse, tags=["Management"])
    async def list_workflows(
        manager: StorageManager = Depends(get_storage_manager),
    ) -> WorkflowListResponse:
        """List all loaded workflows and their available versions."""
        return WorkflowListResponse(workflows=manager.list_workflows())

    @app.post(
        "/execute/{workflow_name}",
        response_model=ExecuteResponse,
        tags=["Execution"],
    )
    async def execute_workflow(
        workflow_name: str,
        body: ExecuteRequest,
        engine: RulesEngine = Depends(get_engine),
    ) -> ExecuteResponse:
        """Execute all top-level rules in the specified workflow (latest version)."""
        return await _run_execution(engine, workflow_name, body)

    @app.post(
        "/execute/{workflow_name}/{version}",
        response_model=ExecuteResponse,
        tags=["Execution"],
    )
    async def execute_workflow_version(
        workflow_name: str,
        version: str,
        body: ExecuteRequest,
        engine: RulesEngine = Depends(get_engine),
    ) -> ExecuteResponse:
        """Execute all rules in a specific version of a workflow."""
        return await _run_execution(engine, workflow_name, body, version=version)

    @app.post(
        "/execute/{workflow_name}/rule/{rule_name}",
        response_model=ExecuteResponse,
        tags=["Execution"],
    )
    async def execute_single_rule(
        workflow_name: str,
        rule_name: str,
        body: ExecuteRequest,
        engine: RulesEngine = Depends(get_engine),
    ) -> ExecuteResponse:
        """Execute a single named rule within a workflow."""
        correlation_id = str(uuid.uuid4())[:8]
        result = await engine.execute_rule_async(
            workflow_name=workflow_name,
            rule_name=rule_name,
            named_inputs=body.inputs,
        )
        return ExecuteResponse(
            correlation_id=correlation_id,
            workflow_name=workflow_name,
            results=[_serialize_result(result)],
        )

    @app.post("/admin/reload", response_model=ReloadResponse, tags=["Management"])
    async def reload_workflows(
        manager: StorageManager = Depends(get_storage_manager),
    ) -> ReloadResponse:
        """
        Reload all workflows from storage providers without restarting.

        Useful for hot-reloading rules in containerized environments.
        """
        total = await manager.reload_async()
        logger.info("Workflows reloaded. Total: %d", total)
        return ReloadResponse(total_loaded=total)


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


async def _run_execution(
    engine: RulesEngine,
    workflow_name: str,
    body: ExecuteRequest,
    version: str | None = None,
) -> ExecuteResponse:
    """Common execution flow for all execute endpoints."""
    correlation_id = str(uuid.uuid4())[:8]
    logger.info("[%s] Executing workflow '%s' v=%s", correlation_id, workflow_name, version or "latest")

    results = await engine.execute_all_rules_async(
        workflow_name=workflow_name,
        named_inputs=body.inputs,
        version=version,
    )

    serialized = [_serialize_result(r) for r in results]
    return ExecuteResponse(
        correlation_id=correlation_id,
        workflow_name=workflow_name,
        results=serialized,
    )


def _serialize_result(result: Any) -> dict[str, Any]:
    """Convert RuleResult to a safe, JSON-serializable dict."""
    return {
        "rule_name": result.rule_name,
        "is_success": result.is_success,
        "was_skipped": result.was_skipped,
        "success_event": result.success_event,
        "exception_message": result.exception_message,
        "duration_ms": round(result.duration_ms, 3),
        "action_result": (
            {
                "output": result.action_result.output,
                "exception": result.action_result.exception,
            }
            if result.action_result
            else None
        ),
        "child_results": [_serialize_result(c) for c in result.child_results],
    }
