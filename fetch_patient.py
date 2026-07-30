"""Recupero dell'anagrafica di un assistito (SORESA) e salvataggio della risposta.

Chiama ``GET /api/v3/system-apis/patients`` per un singolo codice fiscale.
Serve a completare i dati che ``orders`` non espone: residenza, medico di base
e recapiti dell'assistito.

Riusa autenticazione e configurazione ambienti di ``fetch_orders.py``.

Uso:
    uv run --with httpx python fetch_patient.py --fiscal-code RSSMRA80A01H501U
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import httpx

from fetch_orders import ENV_FILE, ENVIRONMENTS, Environment, get_access_token, load_env


def normalize_fiscal_code(value: str) -> str:
    """Valida il codice fiscale prima della chiamata.

    ``fiscalCode`` è opzionale lato API: inviarlo malformato non produce un 404
    ma una ricerca senza filtro, quindi va scartato qui.
    """
    code = value.strip().upper().replace(" ", "")
    if len(code) != 16 or not code.isalnum():
        raise ValueError(f"Codice fiscale non valido: {value!r} (attesi 16 caratteri alfanumerici)")
    return code


def fetch_patient(
    client: httpx.Client,
    env: Environment,
    token: str,
    *,
    fiscal_code: str,
    view: str,
    apikey: str | None,
) -> httpx.Response:
    headers: dict[str, str] = {
        "Authorization": f"Bearer {token}",
        "X-apigw-route-env": env.route_env,
        "X-apigw-route-app": env.route_app,
        "Accept": "application/json",
    }
    if apikey:
        headers["apikey"] = apikey

    params = {"fiscalCode": fiscal_code, "view": view}
    return client.get(f"{env.api_base}/api/v3/system-apis/patients", params=params, headers=headers)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Anagrafica assistito SORESA -> JSON")
    parser.add_argument("--fiscal-code", required=True, help="Codice fiscale dell'assistito")
    parser.add_argument("--env", choices=sorted(ENVIRONMENTS), default="prod", help="Ambiente (default: prod)")
    parser.add_argument("--view", default="ultraverbose", help="Parametro view (default: ultraverbose)")
    parser.add_argument("--env-file", type=Path, default=ENV_FILE, help=f"File credenziali (default: {ENV_FILE.name})")
    parser.add_argument("--out", type=Path, default=None, help="File di output (default: patient_<env>.json)")
    parser.add_argument("--timeout", type=float, default=60.0, help="Timeout richieste in secondi")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    env = ENVIRONMENTS[args.env]

    try:
        fiscal_code = normalize_fiscal_code(args.fiscal_code)
    except ValueError as exc:
        print(f"ERRORE: {exc}", file=sys.stderr)
        return 2

    secrets = load_env(args.env_file)
    client_id = secrets.get("CLIENT_ID")
    client_secret = secrets.get("CLIENT_SECRET")
    apikey = secrets.get("SORESA_APIKEY")

    if not client_id or not client_secret:
        print(f"ERRORE: CLIENT_ID/CLIENT_SECRET mancanti in {args.env_file}", file=sys.stderr)
        return 2

    out_path = args.out or Path(f"patient_{args.env}.json")

    with httpx.Client(timeout=args.timeout) as client:
        print(f"[1/2] Richiesta token OAuth2 ({args.env})...", file=sys.stderr)
        try:
            token = get_access_token(client, env, client_id, client_secret)
        except httpx.HTTPStatusError as exc:
            print(f"ERRORE autenticazione: HTTP {exc.response.status_code}", file=sys.stderr)
            return 1
        print("      token ottenuto.", file=sys.stderr)

        print(f"[2/2] GET patients per {fiscal_code[:6]}...", file=sys.stderr)
        response = fetch_patient(
            client, env, token, fiscal_code=fiscal_code, view=args.view, apikey=apikey
        )

    print(f"      HTTP {response.status_code}", file=sys.stderr)

    try:
        payload: Any = response.json()
    except json.JSONDecodeError:
        payload = {"_nonJsonBody": response.text}

    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Risposta salvata in: {out_path}", file=sys.stderr)

    return 0 if response.is_success else 1


if __name__ == "__main__":
    raise SystemExit(main())
