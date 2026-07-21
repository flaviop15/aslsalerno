"""Routes that render HTML templates."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from src.config import TEMPLATES_DIR
from src.utils.database import get_user_role
from src.utils.session import current_user, require_admin_page, require_page_login

router = APIRouter(tags=["pages"])
templates = Jinja2Templates(directory=TEMPLATES_DIR)


@router.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    if current_user(request) is not None:
        return RedirectResponse(url="/navigation", status_code=303)
    return templates.TemplateResponse(request, "index.html")


@router.get("/upload", response_class=HTMLResponse)
def upload_page(request: Request, user: str = Depends(require_page_login)) -> HTMLResponse:
    return templates.TemplateResponse(request, "upload.html", {"user": user})


@router.get("/navigation", response_class=HTMLResponse)
def navigation_page(request: Request, user: str = Depends(require_page_login)) -> HTMLResponse:
    is_admin = get_user_role(user) == "admin"
    return templates.TemplateResponse(request, "navigation.html", {"user": user, "is_admin": is_admin})


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard_page(request: Request, user: str = Depends(require_page_login)) -> HTMLResponse:
    return templates.TemplateResponse(request, "dashboard.html", {"user": user})


@router.get("/admin/users", response_class=HTMLResponse)
def admin_users_page(request: Request, user: str = Depends(require_admin_page)) -> HTMLResponse:
    return templates.TemplateResponse(request, "admin_users.html", {"user": user})
