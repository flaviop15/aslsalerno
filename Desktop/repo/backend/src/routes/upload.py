"""Appointment Excel upload endpoint — ASL Salerno worklist format."""

import hashlib
import logging
import re
from datetime import date, datetime
from io import BytesIO

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from openpyxl import load_workbook

from src.utils.classifier import compute_no_show
from src.utils.database import save_appointments
from src.utils.session import require_api_login

logger = logging.getLogger(__name__)

router = APIRouter(tags=["upload"], dependencies=[Depends(require_api_login)])

# Maps Italian xlsx column headers → internal field names.
# Keys prefixed with "_" are intermediate values, not stored directly.
COLUMN_MAP: dict[str, str] = {
    "APPUNTAMENTO": "_booking_ref",   # → id
    "ORA": "_ora",                    # combined with sheet date → scheduledDate
    "PAZIENTE": "_paziente",          # split into patientFirstName / patientLastName
    "CODICE FISCALE": "patientCode",
    "DATA NASCITA": "patientBirthDate",
    "TEL. PREN.": "patientPhone",
    "TEL. ANAG.": "_tel_anag",        # fallback when TEL. PREN. is absent
    "TELEFONO": "telefono",
    "EMAIL": "patientEmail",
    "PRESTAZIONE": "productDescription",
    "INDIRIZZO RESIDENZA": "_indirizzo",
    "AGENDA": "executionUnit",
    "STATO": "bookingStatus",
    "PAGATA": "payed",
    "CODICE ESENZIONE": "exemptionCode",
    "MEDICO CURANTE": "attendingDoctor",
    "NRE": "prescriptionAmount",
    "NOTE CUP": "noteCup",
    "COMUNE RESIDENZA": "comuneResidenza",
    "ESITO": "visitOutcomeAsl",
    "ANNOTAZIONI": "annotazioni",
}


def _extract_date_from_title(title: str) -> date | None:
    """Find the first DD/MM/YYYY date in the xlsx title row."""
    m = re.search(r"(\d{2}/\d{2}/\d{4})", str(title or ""))
    if m:
        try:
            return datetime.strptime(m.group(1), "%d/%m/%Y").date()
        except ValueError:
            pass
    return None


def _parse_italian_date(value) -> date | None:
    """Parse DD/MM/YYYY string or openpyxl date/datetime object to a date."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value.strip():
        for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(value.strip(), fmt).date()
            except ValueError:
                continue
    return None


def _scheduled_iso(appt_date: date, ora) -> str:
    """Combine a date with a time string like '10:00' into an ISO datetime."""
    if ora:
        try:
            t = datetime.strptime(str(ora).strip(), "%H:%M").time()
            return datetime.combine(appt_date, t).isoformat()
        except ValueError:
            pass
    return appt_date.isoformat()


def _split_name(paziente) -> tuple[str, str]:
    """'COGNOME NOME' → (firstName, lastName). Last token = first name."""
    parts = str(paziente or "").strip().split()
    if len(parts) >= 2:
        return parts[-1].title(), " ".join(parts[:-1]).title()
    return str(paziente or "").title(), ""


def _sex_from_cf(cf: str | None) -> str | None:
    """Derive M/F from characters 9-10 of an Italian fiscal code."""
    if cf and len(cf) >= 11:
        try:
            return "F" if int(cf[9:11]) >= 40 else "M"
        except ValueError:
            pass
    return None


def _to_payed(value) -> str | None:
    v = str(value or "").strip().lower()
    if v in ("si", "sì", "yes", "true", "1", "pagato"):
        return "pagato"
    if v in ("no", "false", "0", "non_pagato", "non pagato"):
        return "non_pagato"
    if v:
        return "da_verificare"
    return None


_BIGINT_MAX = 2 ** 63 - 1

def _stable_id(booking_ref, cf: str | None, scheduled: str) -> int:
    """Return a stable 63-bit integer id from the booking reference or a hash fallback."""
    if booking_ref is not None:
        try:
            val = int(str(booking_ref).strip())
            if 0 <= val <= _BIGINT_MAX:
                return val
        except (ValueError, TypeError):
            pass
    key = f"{cf or ''}|{scheduled}"
    return int(hashlib.sha256(key.encode()).hexdigest()[:15], 16) % (2 ** 62)


def _age_on(birth: date, reference: date) -> int:
    had_birthday = (reference.month, reference.day) >= (birth.month, birth.day)
    return reference.year - birth.year - (0 if had_birthday else 1)


MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB


def _parse_sheet(rows: list, filename: str, sheet_name: str) -> list[dict]:
    """Parse rows from a single worksheet. Returns [] if the sheet has no recognised patient columns."""
    if not rows:
        return []

    sheet_date: date | None = None
    row_idx = 0
    first_cell = str(rows[0][0] or "")
    if "TELEVISITE" in first_cell.upper() or "AGGIORNAMENTO" in first_cell.upper():
        sheet_date = _extract_date_from_title(first_cell)
        row_idx = 1

    if row_idx >= len(rows):
        return []

    header = [str(c).strip() if c is not None else "" for c in rows[row_idx]]
    row_idx += 1

    col_index: dict[str, int] = {}
    for italian, internal in COLUMN_MAP.items():
        if italian in header:
            col_index[internal] = header.index(italian)

    if "_paziente" not in col_index and "patientCode" not in col_index:
        logger.debug("Sheet '%s' in '%s' has no patient columns — skipping", sheet_name, filename)
        return []

    def _get(row, key: str):
        idx = col_index.get(key)
        return row[idx] if idx is not None and idx < len(row) else None

    appointments: list[dict] = []
    for row in rows[row_idx:]:
        if row is None or all(cell is None for cell in row):
            continue

        first_name, last_name = _split_name(_get(row, "_paziente"))
        cf = str(_get(row, "patientCode") or "").strip().upper() or None
        birth = _parse_italian_date(_get(row, "patientBirthDate"))

        if birth is None:
            logger.warning("Skipping row with missing birth date: %s %s", last_name, first_name)
            continue

        phone = _get(row, "patientPhone") or _get(row, "_tel_anag")
        phone = str(phone).strip() if phone else None

        appt_date = sheet_date or date.today()
        scheduled = _scheduled_iso(appt_date, _get(row, "_ora"))
        appt_id = _stable_id(_get(row, "_booking_ref"), cf, scheduled)

        record = {
            "id": appt_id,
            "patientFirstName": first_name,
            "patientLastName": last_name,
            "patientCode": cf,
            "patientPhone": phone,
            "patientEmail": str(_get(row, "patientEmail") or "").strip() or None,
            "patientSex": _sex_from_cf(cf),
            "patientBirthDate": birth.isoformat(),
            "comuneResidenza": str(_get(row, "comuneResidenza") or "").strip() or None,
            "scheduledDate": scheduled,
            "executionUnit": str(_get(row, "executionUnit") or "").strip() or None,
            "productDescription": str(_get(row, "productDescription") or "").strip() or None,
            "postazione": " ".join(filter(None, [
                str(_get(row, "_indirizzo") or "").strip(),
                str(_get(row, "comuneResidenza") or "").strip(),
            ])) or None,
            "bookingStatus": str(_get(row, "bookingStatus") or "").strip() or None,
            "payed": _to_payed(_get(row, "payed")),
            "prescriptionAmount": str(_get(row, "prescriptionAmount") or "").strip() or None,
            "exemptionCode": str(_get(row, "exemptionCode") or "").strip() or None,
            "attendingDoctor": str(_get(row, "attendingDoctor") or "").strip() or None,
            "noteCup": str(_get(row, "noteCup") or "").strip() or None,
            "telefono": str(_get(row, "telefono") or "").strip() or None,
            "visitOutcomeAsl": str(_get(row, "visitOutcomeAsl") or "").strip() or None,
            "annotazioni": str(_get(row, "annotazioni") or "").strip() or None,
            "no_show": compute_no_show(_age_on(birth, appt_date), seed=appt_id),
            "contacted": False,
        }
        appointments.append(record)

    logger.info("Sheet '%s' in '%s': %d appointments", sheet_name, filename, len(appointments))
    return appointments


def _parse_workbook(content: bytes, filename: str) -> list[dict]:
    """Parse all sheets in an Excel workbook and return a combined list of appointment dicts."""
    try:
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Could not read Excel file '{filename}': {exc}",
        ) from exc

    all_appointments: list[dict] = []
    for sheet in workbook.worksheets:
        rows = list(sheet.iter_rows(values_only=True))
        sheet_appointments = _parse_sheet(rows, filename, sheet.title)
        all_appointments.extend(sheet_appointments)
    workbook.close()

    if not all_appointments:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"No valid appointment rows found in '{filename}'.",
        )

    logger.info("Parsed %d appointments total from '%s'", len(all_appointments), filename)
    return all_appointments


@router.post("/upload")
async def upload_appointments(files: list[UploadFile] = File(...)) -> dict:
    if not files:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No files received.",
        )

    # Read all files first so we can check total size before parsing.
    file_payloads: list[tuple[bytes, str]] = []
    total_bytes = 0
    for file in files:
        logger.info("Received upload: %s", file.filename)
        if not file.filename or not file.filename.lower().endswith(".xlsx"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"'{file.filename}' is not an .xlsx file.",
            )
        content = await file.read()
        total_bytes += len(content)
        if total_bytes > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Total upload size exceeds the 10 MB limit.",
            )
        file_payloads.append((content, file.filename))

    all_appointments: list[dict] = []
    filenames: list[str] = []
    for content, filename in file_payloads:
        appointments = _parse_workbook(content, filename)
        all_appointments.extend(appointments)
        filenames.append(filename)

    stored = save_appointments(all_appointments)
    logger.info("Stored %d appointments total from %d file(s)", stored, len(file_payloads))

    return {
        "filenames": filenames,
        "rows": stored,
        "appointments": all_appointments,
    }
