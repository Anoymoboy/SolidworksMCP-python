"""Docs context and RAG ingestion routes for the Prefab CAD dashboard."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, field_validator

from ..schemas import SafeIdentifier
from ..services import DEFAULT_SESSION_ID, fetch_docs_context, ingest_reference_source

router = APIRouter()


class DocsContextRequest(BaseModel):
    """Request payload for docs-context refresh."""

    session_id: SafeIdentifier = DEFAULT_SESSION_ID
    query: str = "SolidWorks MCP endpoints"


class RagIngestRequest(BaseModel):
    """Request payload for BYO retrieval ingestion from a local path or URL."""

    session_id: SafeIdentifier = DEFAULT_SESSION_ID
    source_path: str
    namespace: SafeIdentifier = "engineering-reference"
    chunk_size: int = 1200
    overlap: int = 200

    @field_validator("namespace", mode="before")
    @classmethod
    def _blank_namespace_is_the_default(cls, v: object) -> object:
        """Treat a cleared namespace box as the default namespace."""
        if isinstance(v, str) and not v.strip():
            return "engineering-reference"
        return v


@router.post("/api/ui/docs/context")
async def docs_context(payload: DocsContextRequest) -> dict[str, Any]:
    """Fetch and cache docs text from the /docs endpoint."""
    return fetch_docs_context(payload.session_id, docs_query=payload.query)


@router.post("/api/ui/rag/ingest")
async def rag_ingest(payload: RagIngestRequest) -> dict[str, Any]:
    """Ingest a local file or URL into the local retrieval index."""
    return ingest_reference_source(
        payload.session_id,
        source_path=payload.source_path,
        namespace=payload.namespace,
        chunk_size=payload.chunk_size,
        overlap=payload.overlap,
    )
