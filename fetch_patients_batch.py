"""Scarica l'anagrafica di tutti gli assistiti presenti in un set di risposte ``orders``.

Una chiamata ``GET /patients`` per codice fiscale distinto. Lo scaricamento è
ripartibile: i codici già presenti in ``--out-dir`` vengono saltati, così
un'interruzione non costringe a rifare le chiamate già andate a buon fine.

Uso:
    uv run --with httpx python fetch_patients_batch.py orders_prod_*_ultraverbose.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import httpx

from fetch_orders import ENV_FILE, ENVIRONMENTS, load_env
from fetch_patient import fetch_patient, normalize_fiscal_code

# Il token OAuth dura ~5 minuti: lo rinnoviamo prima, non dopo, la scadenza.
TOKEN_TTL_SECONDS = 240.0


def collect_patients(paths: list[Path]) -> list[tuple[str, str]]:
    """Estrae le coppie (codice fiscale, cognome) distinte dalle risposte orders."""
    found: dict[str, str] = {}
    for path in sorted(paths):
        payload = json.loads(path.read_text(encoding="utf-8"))
        for record in payload.get("content", []):
            code = ((record.get("patient") or {}).get("code") or "").strip().upper()
            if code and code not in found:
                found[code] = str(record.get("patientLastName") or "?")
    return sorted(found.items(), key=lambda item: item[1])


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Anagrafiche SORESA per i pazienti di orders")
    parser.add_argument("files", nargs="+", type=Path, help="File JSON di risposta orders")
    parser.add_argument("--env", choices=sorted(ENVIRONMENTS), default="prod")
    parser.add_argument("--view", default="ultraverbose")
    parser.add_argument("--env-file", type=Path, default=ENV_FILE)
    parser.add_argument("--out-dir", type=Path, default=Path("patients"))
    parser.add_argument("--timeout", type=float, default=60.0)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    env = ENVIRONMENTS[args.env]

    secrets = load_env(args.env_file)
    client_id = secrets.get("CLIENT_ID")
    client_secret = secrets.get("CLIENT_SECRET")
    apikey = secrets.get("SORESA_APIKEY")
    if not client_id or not client_secret:
        print(f"ERRORE: CLIENT_ID/CLIENT_SECRET mancanti in {args.env_file}", file=sys.stderr)
        return 2

    patients = collect_patients(args.files)
    args.out_dir.mkdir(parents=True, exist_ok=True)

    todo = [(code, name) for code, name in patients if not (args.out_dir / f"{code}.json").exists()]
    print(f"{len(patients)} assistiti distinti, {len(todo)} da scaricare "
          f"({len(patients) - len(todo)} già presenti)", file=sys.stderr)
    if not todo:
        return 0

    # Importato qui per non duplicare la logica di autenticazione di fetch_orders.
    from fetch_orders import get_access_token

    failures: list[str] = []
    with httpx.Client(timeout=args.timeout) as client:
        token = ""
        token_age = 0.0
        for index, (code, name) in enumerate(todo, start=1):
            if not token or time.monotonic() - token_age > TOKEN_TTL_SECONDS:
                token = get_access_token(client, env, client_id, client_secret)
                token_age = time.monotonic()

            started = time.monotonic()
            try:
                response = fetch_patient(
                    client, env, token,
                    fiscal_code=normalize_fiscal_code(code), view=args.view, apikey=apikey,
                )
            except (httpx.HTTPError, ValueError) as exc:
                print(f"  [{index}/{len(todo)}] {name:<14} ERRORE {type(exc).__name__}", file=sys.stderr)
                failures.append(code)
                continue

            elapsed = time.monotonic() - started
            print(f"  [{index}/{len(todo)}] {name:<14} HTTP {response.status_code} ({elapsed:.1f}s)",
                  file=sys.stderr)

            if response.is_success:
                try:
                    payload: Any = response.json()
                except json.JSONDecodeError:
                    payload = {"_nonJsonBody": response.text}
                (args.out_dir / f"{code}.json").write_text(
                    json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
                )
            else:
                failures.append(code)

    print(f"\nScaricati: {len(todo) - len(failures)}/{len(todo)} | falliti: {len(failures)}",
          file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
