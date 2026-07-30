"""Esporta le risposte ``orders`` SORESA (JSON) in due CSV affiancabili.

- ``--out-api``: tutti i campi della risposta, valori come arrivano dall'API
  (timestamp GMT, booleani, segnaposto compresi). Nessuna trasformazione.
- ``--out-db``: le stesse prenotazioni nella forma della tabella
  ``appointments``, applicando il mapping di ``soresa_mapping``.

Stampa inoltre il report di copertura colonna per colonna.

Uso:
    uv run python orders_to_csv.py postman/out_*.json
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

# Il mapping vive nel backend ed è l'unica definizione: questo script lo carica
# dal file invece di tenerne una copia. Si passa da importlib e non da un
# import normale perché ``src/__init__.py`` tira dentro dotenv e la
# configurazione di logging, che qui non servono.
MAPPING_MODULE = (
    Path(__file__).parent / "Desktop" / "repo" / "backend" / "src" / "ingestion" / "mapping.py"
)


def _load_mapping() -> Any:
    spec = importlib.util.spec_from_file_location("soresa_mapping", MAPPING_MODULE)
    if spec is None or spec.loader is None:
        raise ImportError(f"Mapping non caricabile da {MAPPING_MODULE}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


_mapping = _load_mapping()

DB_COLUMNS = _mapping.DB_COLUMNS
MAPPED_SOURCES = _mapping.MAPPED_SOURCES
MAPPING = _mapping.MAPPING
Coverage = _mapping.Coverage
dig = _mapping.dig
leaf_paths = _mapping.leaf_paths
map_order = _mapping.map_order
patient_content = _mapping.patient_content

# Copertura per cui ha senso misurare la percentuale di righe valorizzate.
_MEASURED = (Coverage.DIRECT, Coverage.DERIVED)


def load_records(paths: list[Path]) -> list[tuple[Path, dict[str, Any]]]:
    """Carica i record ordinati per appuntamento: i due CSV restano riga a riga allineati."""
    records: list[tuple[Path, dict[str, Any]]] = []
    for path in sorted(paths):
        payload = json.loads(path.read_text(encoding="utf-8"))
        for record in payload.get("content", []):
            records.append((path, record))
    records.sort(key=lambda item: (
        str(item[1].get("scheduledDateTime")),
        str(item[1].get("patientLastName")),
    ))
    return records


def load_patients(directory: Path) -> dict[str, dict[str, Any]]:
    """Carica le anagrafiche scaricate, indicizzate per codice fiscale."""
    if not directory.is_dir():
        return {}
    patients: dict[str, dict[str, Any]] = {}
    for path in sorted(directory.glob("*.json")):
        content = patient_content(json.loads(path.read_text(encoding="utf-8")))
        if content:
            patients[path.stem.upper()] = content
    return patients


def _write(rows: list[dict[str, Any]], columns: list[str], out: Path) -> None:
    with out.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, delimiter=";", restval="")
        writer.writeheader()
        writer.writerows(rows)


def _as_source_text(value: Any) -> str:
    """Rende il valore com'è nel JSON: booleani minuscoli, niente conversioni."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def write_api_csv(loaded: list[tuple[Path, dict[str, Any]]], out: Path) -> int:
    """Dump grezzo: una colonna per ogni path foglia trovato nelle risposte."""
    columns: list[str] = []
    rows: list[dict[str, str]] = []
    for path, record in loaded:
        flat = leaf_paths(record)
        for key in flat:
            if key not in columns:
                columns.append(key)
        row = {key: _as_source_text(value) for key, value in flat.items()}
        row["sourceFile"] = path.name
        rows.append(row)

    _write(rows, [*columns, "sourceFile"], out)
    return len(columns)


def write_db_csv(rows: list[dict[str, Any]], out: Path) -> None:
    _write(rows, [*DB_COLUMNS, "sourceFile"], out)


def print_coverage(rows: list[dict[str, Any]]) -> None:
    total = len(rows)
    print(f"\n{'COLONNA DB':<20} {'COPERTURA':<10} {'VALORIZZATI':>12}  {'SORGENTE orders':<40} NOTE")
    print("-" * 150)
    for spec in MAPPING:
        if spec.coverage in _MEASURED:
            filled = sum(1 for r in rows if r[spec.column] not in (None, ""))
            stat = f"{filled}/{total} {100 * filled / total:3.0f}%" if total else "n/d"
        else:
            stat = "—"
        source = " | ".join(spec.sources) or "—"
        flag = " [DA CONFERMARE]" if spec.verify else ""
        print(f"{spec.column:<20} {spec.coverage.value:<10} {stat:>12}  {source:<40} {spec.note}{flag}")


def print_unused_sources(records: list[dict[str, Any]]) -> None:
    """Campi presenti nella risposta che nessuna colonna del DB accoglie."""
    seen: dict[str, Any] = {}
    for record in records:
        for path, value in leaf_paths(record).items():
            if path not in MAPPED_SOURCES and value not in (None, "") and path not in seen:
                seen[path] = value

    print(f"\nCAMPI SORESA NON MAPPATI ({len(seen)}) — nessuna colonna DB li ospita")
    print("-" * 150)
    for path, sample in sorted(seen.items()):
        print(f"  {path:<45} es. {str(sample)[:70]}")


def print_gaps() -> None:
    missing = [f for f in MAPPING if f.coverage is Coverage.MISSING]
    verify = [f for f in MAPPING if f.verify]
    print(f"\nGAP: {len(missing)} colonne senza sorgente")
    for spec in missing:
        print(f"  - {spec.column}: {spec.note}")
    print(f"\nDA CONFERMARE: {len(verify)} scelte di mapping")
    for spec in verify:
        print(f"  - {spec.column}: {spec.note}")


def main() -> int:
    parser = argparse.ArgumentParser(description="orders SORESA -> CSV grezzo + CSV schema DB")
    parser.add_argument("files", nargs="+", type=Path, help="File JSON di risposta")
    parser.add_argument("--out-api", type=Path, default=Path("orders_api.csv"),
                        help="CSV con i campi come arrivano dall'API")
    parser.add_argument("--out-db", type=Path, default=Path("orders_db.csv"),
                        help="CSV con le colonne della tabella appointments")
    parser.add_argument("--patients-dir", type=Path, default=Path("patients"),
                        help="Cartella con le anagrafiche <CF>.json (default: patients/)")
    args = parser.parse_args()

    loaded = load_records(args.files)
    records = [record for _, record in loaded]
    patients = load_patients(args.patients_dir)

    n_columns = write_api_csv(loaded, args.out_api)

    rows: list[dict[str, Any]] = []
    missing = 0
    for path, record in loaded:
        code = str(dig(record, "patient.code") or "").upper()
        anagrafica = patients.get(code)
        missing += anagrafica is None
        row = map_order(record, anagrafica)
        row["sourceFile"] = path.name
        rows.append(row)

    write_db_csv(rows, args.out_db)

    print(f"{len(rows)} prenotazioni, {len(patients)} anagrafiche"
          + (f" — {missing} prenotazioni senza anagrafica" if missing else ""))
    print(f"  {args.out_api}: {n_columns} campi API")
    print(f"  {args.out_db}: {len(DB_COLUMNS)} colonne DB")
    print_coverage(rows)
    print_unused_sources(records)
    print_gaps()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
