"""Test del mapping SORESA -> colonne della tabella appointments."""

from typing import Any

from src.ingestion.mapping import DB_COLUMNS, MAPPING, Coverage, map_order


def test_map_order_produce_tutte_le_colonne_dello_schema(
    order: dict[str, Any], patient: dict[str, Any]
) -> None:
    assert set(map_order(order, patient)) == set(DB_COLUMNS)


def test_scheduled_date_convertito_da_gmt_a_ora_italiana(
    order: dict[str, Any], patient: dict[str, Any]
) -> None:
    # Senza conversione l'operatore vedrebbe le 08:00 invece delle 10:00.
    assert map_order(order, patient)["scheduledDate"] == "2026-07-30T10:00:00"


def test_scheduled_date_in_inverno_sposta_di_un_ora_sola(
    order: dict[str, Any], patient: dict[str, Any]
) -> None:
    order["scheduledDateTime"] = "2026-01-15T08:00:00Z"
    assert map_order(order, patient)["scheduledDate"] == "2026-01-15T09:00:00"


def test_indirizzo_unisce_via_e_comune_ignorando_il_civico(
    order: dict[str, Any], patient: dict[str, Any]
) -> None:
    row = map_order(order, patient)
    assert row["indirizzoResidenza"] == "VIA ESEMPIO 1 SALERNO"
    assert row["comuneResidenza"] == "SALERNO"


def test_medico_curante_e_il_medico_di_base_non_chi_ha_prenotato(
    order: dict[str, Any], patient: dict[str, Any]
) -> None:
    row = map_order(order, patient)
    assert row["attendingDoctor"] == "VERDI GIUSEPPE"
    # requestUser.code è l'account di sportello: non deve finire nella colonna.
    assert row["attendingDoctor"] != order["requestUser"]["code"]


def test_postazione_resta_vuota_alla_creazione(
    order: dict[str, Any], patient: dict[str, Any]
) -> None:
    assert map_order(order, patient)["postazione"] is None


def test_telefono_usa_il_primo_recapito_disponibile(
    order: dict[str, Any], patient: dict[str, Any]
) -> None:
    assert map_order(order, patient)["patientPhone"] == "3330000001"


def test_telefono_scarta_i_segnaposto_e_scende_nella_cascata(
    order: dict[str, Any], patient: dict[str, Any]
) -> None:
    order["patientPhoneNumber1"] = None
    order["patientPhoneNumber2"] = "00000000000000"
    order["booking"]["phoneNumber"] = "3339999999"
    row = map_order(order, patient)
    assert row["patientPhone"] == "3339999999"
    # Non restano altri numeri validi da mettere nel campo di appoggio.
    assert row["telefono"] is None


def test_telefono_secondario_conserva_il_numero_in_eccedenza(
    order: dict[str, Any], patient: dict[str, Any]
) -> None:
    order["patientPhoneNumber2"] = "3338888888"
    row = map_order(order, patient)
    assert row["patientPhone"] == "3330000001"
    assert row["telefono"] == "3338888888"


def test_pagamento_tradotto_da_booleano_a_testo(
    order: dict[str, Any], patient: dict[str, Any]
) -> None:
    assert map_order(order, patient)["payed"] == "pagato"
    order["payed"] = False
    assert map_order(order, patient)["payed"] == "non_pagato"


def test_importo_formattato_a_due_decimali(
    order: dict[str, Any], patient: dict[str, Any]
) -> None:
    assert map_order(order, patient)["prescriptionAmount"] == "5.00"


def test_anagrafica_mancante_non_fa_fallire_il_mapping(order: dict[str, Any]) -> None:
    row = map_order(order, None)
    # L'appuntamento entra comunque: perde residenza e medico, non se stesso.
    assert row["id"] == 1000000001
    assert row["scheduledDate"] == "2026-07-30T10:00:00"
    assert row["comuneResidenza"] is None
    assert row["indirizzoResidenza"] is None
    assert row["attendingDoctor"] is None


def test_ogni_colonna_dichiarata_coperta_ha_un_estrattore() -> None:
    derivate = (Coverage.DIRECT, Coverage.DERIVED)
    senza_estrattore = [f.column for f in MAPPING if f.coverage in derivate and f.extract is None]
    assert senza_estrattore == []
