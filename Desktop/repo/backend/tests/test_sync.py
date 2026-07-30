"""Test dell'orchestrazione: costruzione dei record, finestra di date, cache anagrafiche."""

from datetime import date
from typing import Any

import pytest

from src.ingestion.sync import build_record, date_range, sync_range


def test_build_record_aggiunge_no_show_e_contatto(
    order: dict[str, Any], patient: dict[str, Any]
) -> None:
    record = build_record(order, patient)
    assert 0.0 <= record["no_show"] <= 100.0
    assert record["contacted"] is False


def test_no_show_stabile_per_lo_stesso_appuntamento(
    order: dict[str, Any], patient: dict[str, Any]
) -> None:
    # Il seed è l'id: due passate devono dare lo stesso valore, altrimenti a ogni
    # allineamento il rischio mostrato all'operatore cambierebbe da solo.
    assert build_record(order, patient)["no_show"] == build_record(order, patient)["no_show"]


def test_build_record_senza_data_di_nascita_non_calcola_il_rischio(
    order: dict[str, Any], patient: dict[str, Any]
) -> None:
    order["patientBirthDate"] = None
    assert build_record(order, patient)["no_show"] is None


def test_date_range_include_gli_estremi() -> None:
    giorni = list(date_range(date(2026, 7, 30), date(2026, 8, 1)))
    assert giorni == [date(2026, 7, 30), date(2026, 7, 31), date(2026, 8, 1)]


def test_date_range_su_un_giorno_solo_restituisce_quel_giorno() -> None:
    assert list(date_range(date(2026, 7, 30), date(2026, 7, 30))) == [date(2026, 7, 30)]


class FakeClient:
    """Client finto: conta le chiamate senza toccare la rete."""

    def __init__(self, orders_per_day: dict[date, list[dict[str, Any]]]) -> None:
        self._orders = orders_per_day
        self.patient_calls: list[str] = []
        self.failing_days: set[date] = set()

    def orders(self, day: date, **_: Any) -> list[dict[str, Any]]:
        if day in self.failing_days:
            raise ConnectionError("gateway irraggiungibile")
        return self._orders.get(day, [])

    def patient(self, fiscal_code: str, **_: Any) -> dict[str, Any]:
        self.patient_calls.append(fiscal_code)
        return {"residence": {"town": {"name": "NAPOLI"}}}


@pytest.fixture
def saved(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Intercetta save_appointments e raccoglie i record che avrebbe scritto."""
    written: list[dict[str, Any]] = []

    def _fake_save(records: list[dict[str, Any]]) -> int:
        written.extend(records)
        return len(records)

    monkeypatch.setattr("src.ingestion.sync.save_appointments", _fake_save)
    return written


def test_anagrafica_richiesta_una_volta_sola_per_codice_fiscale(
    order: dict[str, Any], saved: list[dict[str, Any]]
) -> None:
    # Lo stesso paziente su due giorni diversi non deve costare due chiamate.
    client = FakeClient({date(2026, 7, 30): [order], date(2026, 7, 31): [order]})
    result = sync_range(client, date(2026, 7, 30), date(2026, 7, 31))  # type: ignore[arg-type]

    assert client.patient_calls == ["RSSMRA80A01H501U"]
    assert result.patients_fetched == 1
    assert len(saved) == 2


def test_un_giorno_fallito_non_ferma_gli_altri(
    order: dict[str, Any], saved: list[dict[str, Any]]
) -> None:
    client = FakeClient({date(2026, 7, 30): [order], date(2026, 7, 31): [order]})
    client.failing_days = {date(2026, 7, 30)}

    result = sync_range(client, date(2026, 7, 30), date(2026, 7, 31))  # type: ignore[arg-type]

    assert result.failed_days == [date(2026, 7, 30)]
    assert len(saved) == 1


def test_anagrafica_non_recuperata_non_perde_la_prenotazione(
    order: dict[str, Any], saved: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    client = FakeClient({date(2026, 7, 30): [order]})
    monkeypatch.setattr(
        client, "patient", lambda *_a, **_k: (_ for _ in ()).throw(ConnectionError("giù"))
    )

    sync_range(client, date(2026, 7, 30), date(2026, 7, 30))  # type: ignore[arg-type]

    assert len(saved) == 1
    assert saved[0]["comuneResidenza"] is None
    assert saved[0]["scheduledDate"] == "2026-07-30T10:00:00"
