"""API routers, grouped by concern."""

from src.routes.admin import router as admin_router
from src.routes.ai import router as ai_router
from src.routes.appointments import router as appointments_router
from src.routes.auth import router as auth_router
from src.routes.mfa import router as mfa_router
from src.routes.pages import router as pages_router
from src.routes.proxy import router as proxy_router
from src.routes.stored import router as stored_router
from src.routes.upload import router as upload_router

__all__ = [
    "admin_router",
    "ai_router",
    "appointments_router",
    "auth_router",
    "mfa_router",
    "pages_router",
    "proxy_router",
    "stored_router",
    "upload_router",
]
