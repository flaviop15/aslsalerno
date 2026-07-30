"""Dati di esempio con la forma delle risposte SORESA.

I valori sono **inventati**: nomi, codici fiscali, recapiti e indirizzi non
appartengono a nessuno. Non sostituirli con record veri presi dall'API — questi
file finiscono nel repository.
"""

from typing import Any

import pytest


@pytest.fixture
def order() -> dict[str, Any]:
    """Una prenotazione come la restituisce ``GET /orders`` (view ultraverbose)."""
    return {
        "id": 1000000001,
        "patient": {"id": "2000000001", "name": "ROSSI MARIO", "code": "RSSMRA80A01H501U"},
        "patientFirstName": "MARIO",
        "patientLastName": "ROSSI",
        "patientSex": {"id": "M", "name": "Maschio"},
        "patientBirthDate": "1980-01-01",
        "patientPhoneNumber1": "3330000001",
        # Segnaposto tipico del CUP quando il recapito non c'è.
        "patientPhoneNumber2": "0000000000",
        "prescription": {"nre": "1500A0000000001"},
        "booking": {
            "id": "1100000001",
            "code": "10000000000001",
            "phoneNumber": "3330000001",
            # L'email della prenotazione è spesso di un familiare, non del paziente.
            "email": "FAMILIARE@ESEMPIO.IT",
            "diary": {"name": "TELEMEDICINA - TEST - CARDIOLOGIA"},
        },
        "product": {"name": "VISITA CARDIOLOGICA DI CONTROLLO", "code": "89013.001"},
        # 08:00 GMT = 10:00 in Italia con l'ora legale.
        "scheduledDateTime": "2026-07-30T08:00:00Z",
        "executionUnit": {"name": "TELEMEDICINA - TEST CARDIOLOGIA"},
        "payed": True,
        "prescriptionAmount": 5.0,
        "exemption": {"code": "E01"},
        "bookingStatus": {"id": "1", "name": "Prenotata"},
        "overallStatus": {"id": "PRN", "name": "Prenotazione"},
        # Account di sportello: non è il medico curante.
        "requestUser": {"code": "BNCLCU75B41F839X"},
        "serviceNote": "PER RINNOVO PIANO TERAPEUTICO",
    }


@pytest.fixture
def patient() -> dict[str, Any]:
    """L'anagrafica corrispondente, come da ``GET /patients``."""
    return {
        "fiscalCode": "RSSMRA80A01H501U",
        "firstName": "MARIO",
        "lastName": "ROSSI",
        "residence": {
            "address": "VIA ESEMPIO 1",
            # Vale '-' su tutti i record osservati: il civico è già in address.
            "streetNumber": "-",
            "postalCode": "84100",
            "town": {"name": "SALERNO"},
            "province": {"id": "SA"},
        },
        "generalPractitioner": {
            "lastName": "VERDI",
            "firstName": "GIUSEPPE",
            "fiscalCode": "VRDGPP70A01H501K",
        },
        "contacts": {"phoneNumbers": ["0000000000", "3330000001"]},
    }
