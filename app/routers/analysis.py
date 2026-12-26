# app/routers/analysis.py

import csv
import io
import ipaddress
import os
import re
import socket
import tempfile
from pathlib import Path
from urllib.parse import urlparse, urlunparse
from uuid import uuid4

import requests
from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.core.config import ALLOWED_HOST, MAX_FILE_SIZE, REQUEST_TIMEOUT
from app.services.checker import create_result, evaluate_html


# ==================================================
# ROUTER AND HTML STORAGE
# ==================================================

router = APIRouter()

# Render/Linux: normally /tmp/rrb_answer_keys
# Windows local development: uses the system temporary directory.
# You can override this with the RRB_HTML_SAVE_DIR environment variable.
SAVED_HTML_DIR = Path(
    os.getenv(
        "RRB_HTML_SAVE_DIR",
        str(Path(tempfile.gettempdir()) / "rrb_answer_keys"),
    )
)
SAVED_HTML_DIR.mkdir(parents=True, exist_ok=True)


# ==================================================
# FETCH HTML FROM DIGIALM
# ==================================================

def fetch_html(url: str) -> bytes:
    """Fetch an HTML answer-key page from the configured Digialm host."""

    # 1. Parse and validate URL.
    try:
        parsed = urlparse(url)
        port = parsed.port  # Can raise ValueError for a malformed port.
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail="Invalid answer-key URL.",
        ) from exc

    if parsed.scheme.lower() != "https":
        raise HTTPException(
            status_code=400,
            detail="Only HTTPS URLs are allowed.",
        )

    allowed_host = str(ALLOWED_HOST).strip().lower()
    requested_host = (parsed.hostname or "").lower()

    if requested_host != allowed_host:
        raise HTTPException(
            status_code=400,
            detail=f"Only URLs from {allowed_host} are allowed.",
        )

    if parsed.username or parsed.password:
        raise HTTPException(
            status_code=400,
            detail="URL credentials are not allowed.",
        )

    if port not in (None, 443):
        raise HTTPException(
            status_code=400,
            detail="Only the standard HTTPS port is allowed.",
        )

    # Normalize duplicate slashes in the path and rebuild the URL using
    # the configured hostname, rather than accepting an arbitrary netloc.
    clean_path = re.sub(r"/{2,}", "/", parsed.path or "/")
    clean_url = urlunparse(
        (
            "https",
            allowed_host,
            clean_path,
            parsed.params,
            parsed.query,
            "",  # Fragments are not sent to the server.
        )
    )

    # 2. DNS validation: reject non-public IP addresses.
    try:
        addresses = socket.getaddrinfo(
            allowed_host,
            443,
            type=socket.SOCK_STREAM,
        )

        ip_addresses = {item[4][0] for item in addresses}
        if not ip_addresses:
            raise HTTPException(
                status_code=502,
                detail="Could not resolve the Digialm server.",
            )

        for address in ip_addresses:
            ip = ipaddress.ip_address(address.split("%")[0])
            if not ip.is_global:
                raise HTTPException(
                    status_code=400,
                    detail="A non-public server address was rejected.",
                )

    except socket.gaierror as exc:
        raise HTTPException(
            status_code=502,
            detail="Could not resolve the Digialm domain.",
        ) from exc

    # 3. Browser-like request headers. This does not bypass CAPTCHA,
    # login requirements, access controls, or an upstream security block.
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": (
            "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
        ),
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"https://{allowed_host}/",
    }

    # 4. Fetch with streaming so the maximum file size is enforced while
    # downloading, rather than only after the complete response is in memory.
    try:
        with requests.Session() as session:
            session.headers.update(headers)

            with session.get(
                clean_url,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
                stream=True,
            ) as response:
                if response.status_code != 200:
                    preview_bytes = next(
                        response.iter_content(chunk_size=1024), b""
                    )
                    preview = preview_bytes[:1000].decode(
                        "utf-8", errors="replace"
                    )
                    raise HTTPException(
                        status_code=502,
                        detail={
                            "message": "Digialm server rejected the request.",
                            "upstream_status": response.status_code,
                            "response_preview": preview,
                            "requested_url": clean_url,
                        },
                    )

                content_type = response.headers.get(
                    "Content-Type", ""
                ).lower()
                if (
                    "text/html" not in content_type
                    and "application/xhtml+xml" not in content_type
                ):
                    raise HTTPException(
                        status_code=502,
                        detail="Digialm did not return an HTML document.",
                    )

                content_length = response.headers.get("Content-Length")
                if content_length:
                    try:
                        if int(content_length) > MAX_FILE_SIZE:
                            raise HTTPException(
                                status_code=413,
                                detail="HTML file exceeds the configured maximum size.",
                            )
                    except ValueError:
                        # Ignore a malformed Content-Length; streamed size
                        # validation below remains authoritative.
                        pass

                chunks: list[bytes] = []
                total_size = 0

                for chunk in response.iter_content(chunk_size=64 * 1024):
                    if not chunk:
                        continue

                    total_size += len(chunk)
                    if total_size > MAX_FILE_SIZE:
                        raise HTTPException(
                            status_code=413,
                            detail="HTML file exceeds the configured maximum size.",
                        )

                    chunks.append(chunk)

                html_bytes = b"".join(chunks)

                if not html_bytes:
                    raise HTTPException(
                        status_code=502,
                        detail="Digialm returned an empty response.",
                    )

                return html_bytes

    except HTTPException:
        raise
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Digialm connection failed: {exc}",
        ) from exc


# ==================================================
# SAVE HTML FILE AND READ IT BACK
# ==================================================

def save_and_read_html(html_bytes: bytes) -> tuple[bytes, str]:
    """Save downloaded HTML to disk, then return the bytes read from disk."""

    if not html_bytes:
        raise HTTPException(
            status_code=400,
            detail="Downloaded HTML is empty.",
        )

    if len(html_bytes) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="HTML file exceeds the configured maximum size.",
        )

    filename = f"answer_key_{uuid4().hex}.html"
    saved_html_path = SAVED_HTML_DIR / filename

    try:
        # fetch_html returns bytes, so write_bytes/read_bytes must be used.
        saved_html_path.write_bytes(html_bytes)
        saved_html_bytes = saved_html_path.read_bytes()
    except OSError as exc:
        raise HTTPException(
            status_code=500,
            detail="Downloaded answer-key HTML could not be saved or read.",
        ) from exc

    return saved_html_bytes, filename


# ==================================================
# COMMON ANALYSIS FUNCTION
# ==================================================

def analyze_content(html, source: str) -> dict:
    """Use the existing checker service and preserve its result format."""

    try:
        questions = evaluate_html(html)
        result = create_result(questions, source)

        return {
            "success": True,
            "message": "Answer key analyzed successfully.",
            "data": result,
        }

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Analysis failed: {exc}",
        ) from exc


# ==================================================
# GET: ANALYZE DIGIALM URL
# ==================================================

@router.get("/url")
def analyze_url(
    url: str = Query(
        ...,
        description="Complete RRB Digialm answer-key URL",
    ),
):
    # Step 1: Fetch HTML from the Digialm URL.
    html_bytes = fetch_html(url)

    # Step 2: Save HTML to a .html file and read that file back.
    saved_html_bytes, saved_filename = save_and_read_html(html_bytes)

    # Step 3: Analyze the saved file's contents.
    result = analyze_content(
        saved_html_bytes,
        source=url,
    )

    # Add the saved filename without changing existing summary fields.
    if isinstance(result.get("data"), dict):
        result["data"]["saved_html_file"] = saved_filename

    return result


# ==================================================
# POST: UPLOAD HTML FILE
# ==================================================

@router.post("/file")
async def analyze_file(
    file: UploadFile = File(
        ...,
        description="Upload Digialm HTML file",
    ),
):
    filename = file.filename or ""

    if not filename.lower().endswith((".html", ".htm")):
        raise HTTPException(
            status_code=400,
            detail="Only .html and .htm files are supported.",
        )

    try:
        html = await file.read(MAX_FILE_SIZE + 1)
    finally:
        await file.close()

    if len(html) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="Maximum file size is 10 MB.",
        )

    if not html:
        raise HTTPException(
            status_code=400,
            detail="Uploaded HTML file is empty.",
        )

    return analyze_content(
        html,
        source=Path(filename).name,
    )


# ==================================================
# POST: HTML THROUGH JSON
# ==================================================

class HTMLRequest(BaseModel):
    html: str = Field(
        ...,
        min_length=1,
        description="Complete Digialm HTML source",
    )


@router.post("/html")
def analyze_html(request: HTMLRequest):
    html_bytes = request.html.encode("utf-8")

    if len(html_bytes) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="HTML content exceeds the configured maximum size.",
        )

    return analyze_content(
        request.html,
        source="JSON HTML input",
    )


# ==================================================
# GET: DOWNLOAD CSV
# ==================================================

@router.get("/csv")
def download_csv(
    url: str = Query(
        ...,
        description="Digialm answer-key URL",
    ),
):
    # Use the same fetch -> save -> read flow as the URL analysis endpoint.
    html_bytes = fetch_html(url)
    saved_html_bytes, _saved_filename = save_and_read_html(html_bytes)

    questions = evaluate_html(saved_html_bytes)

    output = io.StringIO()
    fields = [
        "question_id",
        "section",
        "question",
        "your_answer",
        "correct_answer",
        "result",
        "marks",
    ]

    writer = csv.DictWriter(
        output,
        fieldnames=fields,
        extrasaction="ignore",
    )
    writer.writeheader()

    for question in questions:
        writer.writerow({
            key: question.get(key)
            for key in fields
        })

    content = io.BytesIO(
        output.getvalue().encode("utf-8-sig")
    )

    return StreamingResponse(
        content,
        media_type="text/csv",
        headers={
            "Content-Disposition": "attachment; filename=rrb_result.csv"
        },
    )
