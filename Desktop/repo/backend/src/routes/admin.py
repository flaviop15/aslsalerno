"""Admin-only API routes for user management."""

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from src.utils.database import create_user, delete_user, list_users
from src.utils.rate_limit import list_blocked, unblock
from src.utils.session import require_admin

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin", tags=["admin"])


class CreateUserRequest(BaseModel):
    email: str
    password: str
    full_name: str
    role: str = "operatore"


@router.get("/users")
def get_users(admin: str = Depends(require_admin)) -> list[dict]:
    return list_users()


@router.post("/users", status_code=status.HTTP_201_CREATED)
def post_user(req: CreateUserRequest, admin: str = Depends(require_admin)) -> dict:
    if req.role not in ("admin", "operatore"):
        raise HTTPException(status_code=400, detail="Ruolo non valido")
    try:
        create_user(req.email, req.password, req.full_name, req.role)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    logger.info("Admin %s created user %s", admin, req.email)
    return {"ok": True}


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_user(user_id: int, admin: str = Depends(require_admin)) -> None:
    if not delete_user(user_id):
        raise HTTPException(status_code=404, detail="Utente non trovato o non eliminabile")
    logger.info("Admin %s deleted user id=%s", admin, user_id)


@router.get("/blocked-ips")
def get_blocked_ips(admin: str = Depends(require_admin)) -> list[dict]:
    return list_blocked()


@router.delete("/blocked-ips/{ip}", status_code=status.HTTP_204_NO_CONTENT)
def unblock_ip(ip: str, admin: str = Depends(require_admin)) -> None:
    if not unblock(ip):
        raise HTTPException(status_code=404, detail="IP non trovato nella blacklist")
    logger.info("Admin %s unblocked IP %s", admin, ip)
