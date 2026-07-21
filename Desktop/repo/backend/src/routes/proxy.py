"""Reverse-proxy for the external Agenas dashboard (HTTP → HTTPS bridge)."""

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import Response

UPSTREAM = "http://52.57.145.183:8080"

router = APIRouter(tags=["proxy"])


@router.get("/agenas-proxy/{path:path}")
async def agenas_proxy(path: str, request: Request) -> Response:
    url = f"{UPSTREAM}/{path}"
    async with httpx.AsyncClient(follow_redirects=True, timeout=15) as client:
        upstream = await client.get(url, params=dict(request.query_params))

    headers = {
        k: v for k, v in upstream.headers.items()
        if k.lower() not in {"transfer-encoding", "content-encoding", "content-length"}
    }
    return Response(content=upstream.content, status_code=upstream.status_code, headers=headers)
