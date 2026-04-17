"""Serve static files (policy PDFs) for the frontend."""

import re
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

# Use a fixed relative path: from api/routes/ go up to project root / pdfs
_PDFS_DIR = Path(__file__).resolve().parents[6] / "pdfs"

router = APIRouter()

# Sanitize: only allow safe filenames (alphanumeric, Chinese chars, dash, underscore, dot)
_VALID_FILENAME = re.compile(r"^[\w\u4e00-\u9fff.-]+$")


def _validate_filename(filename: str) -> Path:
    """Return a safe Path for the given filename, or raise HTTPException."""
    if not filename or ".." in filename or filename.startswith("/"):
        raise HTTPException(status_code=400, detail="Invalid filename")
    if not _VALID_FILENAME.match(filename):
        raise HTTPException(status_code=400, detail="Invalid filename")
    target = _PDFS_DIR / filename
    try:
        target = target.resolve()
    except (OSError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid filename")
    if not target.is_relative_to(_PDFS_DIR):
        raise HTTPException(status_code=403, detail="Forbidden")
    if not target.exists():
        raise HTTPException(status_code=404, detail="File not found")
    return target


def _format_filename_for_header(filename: str) -> str:
    """Return RFC 5987 (RFC 6266) encoded filename for Content-Disposition."""
    # RFC 5987: filename*=UTF-8''%XX%XX...
    encoded = quote(filename, safe="")
    return f"filename*=UTF-8''{encoded}"


@router.get("/pdfs/{filename}")
async def serve_pdf(filename: str) -> FileResponse:
    """Serve a policy PDF file.

    Example: GET /files/pdfs/00-2022级通识培养方案.pdf
    """
    path = _validate_filename(filename)
    return FileResponse(
        path,
        media_type="application/pdf",
        headers={"Content-Disposition": f"inline; {_format_filename_for_header(filename)}"},
    )
