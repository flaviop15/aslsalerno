"""Appointment listing and natural-language search."""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from src.text_to_query import text_to_query
from src.utils.session import require_api_login

router = APIRouter(tags=["appointments"], dependencies=[Depends(require_api_login)])


class SearchRequest(BaseModel):
    query: str


class SearchResponse(BaseModel):
    sql: str  # the generated SQL query, for transparency
    ids: list[int]  # kept for compatibility
    keys: list[str]  # composite "id|scheduledDate" keys, in ranked order


@router.post("/search")
def search(request: SearchRequest) -> SearchResponse:
    """Turn a natural-language query into SQL and return the matched ids.

    The frontend already holds the full appointment list, so we only return
    the ids (in ranked query order) and let it filter/reorder locally.
    """
    if not request.query.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Query must not be empty",
        )

    try:
        outcome = text_to_query(request.query)
    except Exception as exc:  # LLM/SQL failures -> client-facing 400
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Could not process query: {exc}",
        ) from exc

    ids = [int(row["id"]) for row in outcome["results"] if row.get("id") is not None]
    keys = [
        f"{int(row['id'])}|{row['scheduledDate']}"
        for row in outcome["results"]
        if row.get("id") is not None and row.get("scheduledDate") is not None
    ]
    return SearchResponse(sql=outcome["query"], ids=ids, keys=keys)
