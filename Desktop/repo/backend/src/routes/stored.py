"""Read-side API: serve appointments from the PostgreSQL database."""

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from src.utils.database import (
    FrozenRecordError,
    ValidationError,
    read_appointments,
    read_audit_log,
    update_record,
    update_statuses,
)
from src.utils.session import require_api_login

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/db", tags=["db"], dependencies=[Depends(require_api_login)])


class StatusUpdate(BaseModel):
    """Batch update for contacted/shown flags (toolbar save)."""

    id: int
    scheduledDate: str
    contacted: bool = False
    shown: bool = False


class RecordUpdate(BaseModel):
    """Full single-record update from the detail modal."""

    id: int
    scheduledDate: str
    contacted: bool = False
    shown: bool = False
    notes: str | None = None
    outcome: str | None = None
    outcome_reason: str | None = None
    # Patient fields
    patientFirstName: str | None = None
    patientLastName: str | None = None
    patientCode: str | None = None
    patientBirthDate: str | None = None
    patientSex: str | None = None
    patientPhone: str | None = None
    patientEmail: str | None = None
    # Appointment fields
    productDescription: str | None = None
    executionUnit: str | None = None
    attendingDoctor: str | None = None
    exemptionCode: str | None = None
    bookingStatus: str | None = None
    payed: str | None = None
    prescriptionAmount: str | None = None
    no_show: float | None = None
    # Contact / outcome fields
    postazione: str | None = None
    alternativePhone: str | None = None
    alternativePhoneRef: str | None = None
    visitOutcomeAsl: str | None = None


@router.get("/appointments")
def list_stored_appointments(past: bool = False, upcoming: bool = False) -> list[dict]:
    """Return stored appointments; ``past=true`` for before today, ``upcoming=true`` for today+."""
    appointments = read_appointments(past_only=past, upcoming_only=upcoming)
    logger.info(
        "Returning %d appointments (past_only=%s, upcoming_only=%s)", len(appointments), past, upcoming
    )
    return appointments


@router.post("/appointments/status")
def save_appointment_statuses(
    updates: list[StatusUpdate],
    operator: str = Depends(require_api_login),
) -> dict:
    """Persist the contacted/shown flags edited via the table (batch)."""
    count = update_statuses([u.model_dump() for u in updates], operator)
    logger.info("Persisted status changes for %d appointments (operator=%s)", count, operator)
    return {"updated": count}


@router.post("/appointments/record")
def save_appointment_record(
    update: RecordUpdate,
    operator: str = Depends(require_api_login),
) -> dict:
    """Persist all editable fields for a single appointment (detail modal)."""
    try:
        modified = update_record(update.model_dump(), operator)
    except FrozenRecordError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    logger.info(
        "Record update for appointment %d/%s by %s (modified=%s)",
        update.id,
        update.scheduledDate,
        operator,
        modified,
    )
    return {"updated": 1 if modified else 0}


@router.get("/audit")
def list_audit_log(appointment_id: int | None = None) -> list[dict]:
    """Return the audit log, optionally filtered by appointment id."""
    entries = read_audit_log(appointment_id)
    return entries
