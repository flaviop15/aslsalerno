import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from src.config import STATIC_DIR
from src.routes import (
    admin_router,
    ai_router,
    appointments_router,
    auth_router,
    mfa_router,
    pages_router,
    proxy_router,
    stored_router,
)
from src.utils.database import migrate_appointments_table, seed_users
from src.utils.session import NotAuthenticatedError


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed_users()
    migrate_appointments_table()
    yield


app = FastAPI(title="ASL Backend", lifespan=lifespan)


@app.exception_handler(NotAuthenticatedError)
def _redirect_to_login(request: Request, exc: NotAuthenticatedError) -> RedirectResponse:
    """Send unauthenticated visitors of protected pages to the login screen."""
    return RedirectResponse(url="/", status_code=303)

CORS_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("CORS_ALLOW_ORIGINS", "http://localhost:5173").split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

app.include_router(pages_router)
app.include_router(auth_router)
app.include_router(mfa_router)
app.include_router(admin_router)
app.include_router(appointments_router)
app.include_router(stored_router)
app.include_router(ai_router)
app.include_router(proxy_router)
