from pathlib import Path
from secrets import compare_digest
from tempfile import TemporaryDirectory
from typing import Annotated

from fastapi import APIRouter, File, Header, HTTPException, UploadFile
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.rag.vectorstore import add_documents
from app.rag.workflow import ask
from app.services.audit import write_audit
from app.services.ingestion import SUPPORTED, chunk_documents, load_file

router = APIRouter(prefix="/api")
settings = get_settings()

class ChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=3000)


@router.get("/health")
def health():
    return {"status": "ok", "service": settings.app_name}


@router.post("/chat")
def chat(payload: ChatRequest):
    try:
        result = ask(payload.question)
        write_audit(payload.question, result["source_used"], result.get("trace", []))

        return {
            "answer": result["answer"],
            "source_used": result["source_used"],
            "trace": result.get("trace", []),
            "citations": result.get("citations", []),
            "rewritten_query": result.get("current_query", payload.question),

        }

    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc



@router.post("/ingest")
async def ingest(file: Annotated[UploadFile, File()], x_admin_key: Annotated[str, Header()] = ""):
    try:
        if not settings.admin_api_key or not compare_digest(
            x_admin_key.encode("utf-8"), settings.admin_api_key.encode("utf-8")
        ):
            raise HTTPException(status_code=401, detail="Invalid admin key")
        filename = Path((file.filename or "").replace("\\", "/")).name
        suffix = Path(filename).suffix.lower()
        if suffix not in SUPPORTED:
            raise HTTPException(status_code=400, detail=f"Supported: {', '.join(sorted(SUPPORTED))}")
        upload_dir = Path(settings.upload_dir)
        upload_dir.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix="ingest-", dir=upload_dir) as staging:
            dest = Path(staging) / f"document{suffix}"
            size = 0
            with dest.open("wb") as output:
                while block := await file.read(64 * 1024):
                    size += len(block)
                    if size > settings.max_upload_bytes:
                        raise HTTPException(status_code=413, detail="Document exceeds upload limit")
                    output.write(block)
            try:
                docs = await run_in_threadpool(load_file, dest)
                # Stable display names survive removal of the temporary parser input.
                for doc in docs:
                    doc.metadata["source"] = filename
                chunks = await run_in_threadpool(chunk_documents, docs)
            except Exception as exc:
                raise HTTPException(status_code=422, detail="Document could not be parsed") from exc
            if not any(chunk.page_content.strip() for chunk in chunks):
                raise HTTPException(status_code=422, detail="Document contains no indexable text")
            try:
                ids = await run_in_threadpool(add_documents, chunks)
            except Exception as exc:
                raise HTTPException(status_code=502, detail="Document indexing failed") from exc
        return {"message": "Document indexed", "file": filename,
                "chunks": len(chunks), "ids_created": len(ids)}
    finally:
        await file.close()
