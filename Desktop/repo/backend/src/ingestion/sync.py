"""Allineamento delle prenotazioni Televisita da SORESA al database.

Per ogni giorno dell'intervallo recupera le prenotazioni, risolve l'anagrafica
di ciascun assistito (una volta sola per codice fiscale) e scrive tramite
``save_appointments``, che preserva i campi compilati dagli operatori.

Eseguibile in due modi:

    python -m src.ingestion.sync --from 2026-07-30 --to 2026-08-03   # una passata
    python -m src.ingestion.sync --loop                              # servizio
"""

from __future__ import annotations

import argparse
import logging
import os
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from src.ingestion.client import SoresaClient, SoresaConfigError
from src.ingestion.mapping import LOCAL_TZ, age_at_appointment, dig, map_order
from src.utils.classifier import compute_no_show
from src.utils.database import save_appointments

logger = logging.getLogger(__name__)

# Finestra allineata a ogni passata: da oggi a oggi + N giorni.
DEFAULT_DAYS_AHEAD = 30
DEFAULT_INTERVAL_SECONDS = 3600


@dataclass
class SyncResult:
    """Esito di una passata."""

    days: int = 0
    appointments: int = 0
    patients_fetched: int = 0
    failed_days: list[date] = field(default_factory=list)

    def summary(self) -> str:
        text = (
            f"{self.appointments} prenotazioni su {self.days} giorni, "
            f"{self.patients_fetched} anagrafiche recuperate"
        )
        if self.failed_days:
            text += f", {len(self.failed_days)} giorni falliti"
        return text


def date_range(start: date, end: date) -> Iterator[date]:
    """Giorni da ``start`` a ``end`` inclusi (l'API accetta un giorno per chiamata)."""
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def build_record(
    order: dict[str, Any], patient: dict[str, Any] | None
) -> dict[str, Any]:
    """Riga pronta per ``save_appointments``.

    Il mapping copre i campi che arrivano dalla sorgente; qui si aggiungono i
    due che l'ingestion ha sempre calcolato: la stima di no-show e il flag di
    contatto iniziale.
    """
    record = map_order(order, patient)
    age = age_at_appointment(order)
    identifier = record.get("id")
    if age is not None and isinstance(identifier, int):
        record["no_show"] = compute_no_show(age, seed=identifier)
    record["contacted"] = False
    return record


def sync_range(
    client: SoresaClient,
    start: date,
    end: date,
    *,
    booking_status_mask: int = 1,
    patient_cache: dict[str, dict[str, Any]] | None = None,
) -> SyncResult:
    """Allinea l'intervallo di date e restituisce il conteggio di quanto scritto."""
    cache = patient_cache if patient_cache is not None else {}
    result = SyncResult()
    records: list[dict[str, Any]] = []

    for day in date_range(start, end):
        result.days += 1
        try:
            orders = client.orders(day, booking_status_mask=booking_status_mask)
        except Exception:
            logger.exception("Recupero prenotazioni fallito per %s, giorno saltato", day)
            result.failed_days.append(day)
            continue

        for order in orders:
            code = str(dig(order, "patient.code") or "").strip().upper()
            if code and code not in cache:
                try:
                    cache[code] = client.patient(code)
                    result.patients_fetched += 1
                except Exception:
                    # Senza anagrafica la prenotazione entra comunque: perde
                    # residenza e medico di base, non l'appuntamento.
                    logger.exception("Anagrafica non recuperata per %s", code[:6])
                    cache[code] = {}
            records.append(build_record(order, cache.get(code)))

        logger.info("%s: %d prenotazioni", day, len(orders))

    if records:
        result.appointments = save_appointments(records)
    return result


def run_once(start: date, end: date, *, booking_status_mask: int = 1) -> SyncResult:
    with SoresaClient.from_environment() as client:
        return sync_range(client, start, end, booking_status_mask=booking_status_mask)


def _window(days_ahead: int) -> tuple[date, date]:
    """Finestra da allineare, ancorata all'oggi italiano.

    Non ``date.today()``: dipenderebbe dal fuso del container, e a container in
    UTC dopo mezzanotte a Roma la finestra partirebbe dal giorno prima.
    """
    today = datetime.now(LOCAL_TZ).date()
    return today, today + timedelta(days=days_ahead)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Allineamento prenotazioni SORESA -> DB")
    parser.add_argument("--from", dest="start", help="Data iniziale YYYY-MM-DD")
    parser.add_argument("--to", dest="end", help="Data finale YYYY-MM-DD")
    parser.add_argument(
        "--days-ahead", type=int,
        default=int(os.getenv("SORESA_SYNC_DAYS_AHEAD", DEFAULT_DAYS_AHEAD)),
        help="Giorni futuri da allineare quando --from/--to non sono indicati",
    )
    parser.add_argument(
        "--status-mask", type=int, default=int(os.getenv("SORESA_SYNC_STATUS_MASK", "1")),
        help="bookingStatusMask: 1=Prenotato, 2=Cancellato, 8=Erogato (sommabili)",
    )
    parser.add_argument("--loop", action="store_true", help="Ripete a intervalli regolari")
    parser.add_argument(
        "--interval", type=int,
        default=int(os.getenv("SORESA_SYNC_INTERVAL_SECONDS", DEFAULT_INTERVAL_SECONDS)),
        help="Secondi fra una passata e la successiva con --loop",
    )
    return parser.parse_args()


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    )
    args = parse_args()

    if args.start and args.end:
        start, end = date.fromisoformat(args.start), date.fromisoformat(args.end)
        if start > end:
            logger.error("Intervallo non valido: %s successivo a %s", start, end)
            return 2
    elif args.start or args.end:
        logger.error("--from e --to vanno indicati insieme")
        return 2
    else:
        start, end = _window(args.days_ahead)

    try:
        with SoresaClient.from_environment() as client:
            while True:
                started = time.monotonic()
                result = sync_range(client, start, end, booking_status_mask=args.status_mask)
                logger.info(
                    "Allineamento completato in %.1fs: %s",
                    time.monotonic() - started, result.summary(),
                )
                if not args.loop:
                    return 1 if result.failed_days else 0
                time.sleep(args.interval)
                # In loop la finestra scorre con il calendario.
                if not args.start:
                    start, end = _window(args.days_ahead)
    except SoresaConfigError as exc:
        logger.error("Configurazione SORESA incompleta: %s", exc)
        return 2
    except KeyboardInterrupt:
        logger.info("Interrotto")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
