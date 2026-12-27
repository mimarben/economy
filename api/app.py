from contextlib import asynccontextmanager
import asyncio
from typing import AsyncIterator

import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from jwt import InvalidTokenError
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError

from config import DevelopmentConfig, get_config
from db.database import get_db_session, init_db
from routers import register_routers
from services.auth.jwt_service import decode_token
from services.auth.token_store import revoked_tokens
from services.core.response_service import Response
from services.logs.logger_service import setup_logger
from services.savings.saving_service import SavingService
from utils.i18n import reset_locale, set_locale


logger = setup_logger("main")


def _process_matured_deposits() -> int:
    with get_db_session() as db:
        return len(SavingService(db).process_matured())


async def _deposit_settlement_loop() -> None:
    while True:
        try:
            settled = await asyncio.to_thread(_process_matured_deposits)
            if settled:
                logger.info("Settled %s matured term deposits", settled)
        except Exception:
            logger.exception("Could not process matured term deposits")
        await asyncio.sleep(3600)


def create_app(config_class=None) -> FastAPI:
    config_class = config_class or get_config()
    validator = getattr(config_class, "validate", None)
    if callable(validator):
        validator()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if getattr(config_class, "INIT_DB_ON_STARTUP", False):
            init_db()
        settlement_task = asyncio.create_task(_deposit_settlement_loop())
        try:
            yield
        finally:
            settlement_task.cancel()
            try:
                await settlement_task
            except asyncio.CancelledError:
                pass

    app = FastAPI(title="Economy API", lifespan=lifespan)
    cors = getattr(config_class, "CORS", DevelopmentConfig.CORS)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors["origins"],
        allow_methods=cors["methods"],
        allow_headers=cors["allow_headers"],
    )

    @app.middleware("http")
    async def select_locale(request: Request, call_next):
        language = request.query_params.get("lang")
        if not language:
            accepted_languages = request.headers.get("accept-language", "")
            language = "es" if accepted_languages.lower().startswith("es") else "en"
        request.state.language = language
        locale_token = set_locale(language)
        try:
            return await call_next(request)
        finally:
            reset_locale(locale_token)

    @app.get("/health", tags=["system"])
    def health_check():
        return {"status": "ok"}

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_request: Request, error: RequestValidationError):
        errors = error.errors()
        body = getattr(error, 'body', None)
        logger.error("RequestValidationError: %s", errors)
        if body is not None:
            logger.error("Request body: %s", body)
        import json
        return Response.error("VALIDATION_ERROR", json.dumps(errors, default=str), 400, "main")

    @app.exception_handler(Exception)
    async def handle_exception(request: Request, error: Exception):
        logger.exception("Unhandled exception")
        locale_token = set_locale(getattr(request.state, "language", "en"))
        try:
            if isinstance(error, SQLAlchemyTimeoutError):
                return Response.error(
                    "DATABASE_ERROR",
                    "DB_CONNECTION_TIMEOUT",
                    500,
                    "main",
                )
            return Response.error("INTERNAL_ERROR", "UNEXPECTED_ERROR", 500, "main")
        finally:
            reset_locale(locale_token)

    @app.middleware("http")
    async def require_auth(request: Request, call_next):
        """Middleware de autenticación JWT.

        Protege todas las rutas excepto /health, /auth/* y docs.
        NOTA: FastAPI 0.162.0 no hereda las dependencias de include_router
        a los sub-routers (bug _IncludedRouter), por lo que la autenticación
        se aplica aquí como middleware en lugar de via dependencies.
        """
        path = request.url.path

        # Rutas públicas
        if path in ("/health", "/openapi.json", "/docs", "/redoc",
                     "/docs/oauth2-redirect"):
            return await call_next(request)

        # /auth/* son públicos (register, login, refresh, logout, me)
        if path.startswith("/auth/"):
            return await call_next(request)

        

        # El prefijo /api/ lo añade register_routers
        api_path = path
        for pfx in ("/api",):
            if api_path.startswith(pfx):
                api_path = api_path[len(pfx):] or "/"

        # /auth/* también bajo el prefijo
        if api_path.startswith("/auth/"):
            return await call_next(request)

        # Extraer Bearer token
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            from starlette.responses import JSONResponse
            return JSONResponse(
                status_code=401,
                content={"status": "error", "code": "AUTH_TOKEN_MISSING", "message": "Token de acceso requerido"},
                headers={"WWW-Authenticate": "Bearer"},
            )

        token_str = auth_header.removeprefix("Bearer ").strip()

        # Personal Access Tokens (pat_*) bypass the JWT middleware;
        # the dual dependency (require_access_token_or_pat) validates them.
        if token_str.startswith("pat_"):
            request.state.token_payload = {"sub": "0", "role": "pat"}
            request.state.user_id = 0
            request.state.user_role = "pat"
            return await call_next(request)

        try:
            payload = decode_token(token_str, "access")
        except InvalidTokenError:
            from starlette.responses import JSONResponse
            return JSONResponse(
                status_code=401,
                content={"status": "error", "code": "AUTH_TOKEN_INVALID", "message": "Token inválido o expirado"},
                headers={"WWW-Authenticate": "Bearer"},
            )

        # Verificar revocación
        jti = payload.get("jti", "")
        if revoked_tokens.is_revoked(jti):
            from starlette.responses import JSONResponse
            return JSONResponse(
                status_code=401,
                content={"status": "error", "code": "AUTH_TOKEN_REVOKED", "message": "Token revocado"},
                headers={"WWW-Authenticate": "Bearer"},
            )

        # Guardar payload en request.state para que los handlers lo usen
        request.state.token_payload = payload
        request.state.user_id = int(payload["sub"])
        request.state.user_role = payload.get("role", "")

        return await call_next(request)

    register_routers(app, url_prefix=getattr(config_class, "PREFIX", "/api"))
    return app


app = create_app()


if __name__ == "__main__":
    uvicorn.run(
        "app:app",
        host=DevelopmentConfig.HOST,
        port=DevelopmentConfig.PORT,
        reload=DevelopmentConfig.DEBUG,
    )
