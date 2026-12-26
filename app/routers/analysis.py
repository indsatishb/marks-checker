
# app/routers/analysis.py

import re
import socket
import ipaddress
import requests
import csv
import io

from urllib.parse import urlparse, urlunparse

from fastapi import (
    APIRouter,
    HTTPException,
    Query,
    UploadFile,
    File
)

from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.core.config import (
    ALLOWED_HOST,
    REQUEST_TIMEOUT,
    MAX_FILE_SIZE
)

from app.services.checker import (
    evaluate_html,
    create_result
)


# ==================================================
# ROUTER
# ==================================================

router = APIRouter()


# ==================================================
# FETCH HTML FROM DIGIALM
# ==================================================

def fetch_html(url: str):

    # 1. URL VALIDATION

    parsed = urlparse(url)

    if parsed.scheme != "https":
        raise HTTPException(
            status_code=400,
            detail="Only HTTPS URLs are allowed."
        )

    if parsed.hostname != ALLOWED_HOST:
        raise HTTPException(
            status_code=400,
            detail="Invalid Digialm domain."
        )

    if parsed.username or parsed.password:
        raise HTTPException(
            status_code=400,
            detail="URL credentials are not allowed."
        )

    # Normalize duplicate slashes in path.

    clean_path = re.sub(r"/{2,}", "/", parsed.path)

    clean_url = urlunparse((
        parsed.scheme,
        parsed.netloc,
        clean_path,
        parsed.params,
        parsed.query,
        ""
    ))

    # 2. DNS VALIDATION

    try:
        addresses = socket.getaddrinfo(
            ALLOWED_HOST,
            None,
            type=socket.SOCK_STREAM
        )

        ip_addresses = {
            item[4][0]
            for item in addresses
        }

        if not ip_addresses:
            raise HTTPException(
                status_code=502,
                detail="Could not resolve Digialm server."
            )

        for ip in ip_addresses:
            if not ipaddress.ip_address(ip).is_global:
                raise HTTPException(
                    status_code=400,
                    detail="Non-public server address rejected."
                )

    except socket.gaierror:
        raise HTTPException(
            status_code=502,
            detail="Could not resolve Digialm domain."
        )

    # 3. REQUEST HEADERS

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": (
            "text/html,application/xhtml+xml,"
            "application/xml;q=0.9,*/*;q=0.8"
        ),
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://rrb.digialm.com/"
    }

    session = requests.Session()
    session.headers.update(headers)

    try:

        # 4. FETCH HTML

        response = session.get(
            clean_url,
            timeout=REQUEST_TIMEOUT,
            allow_redirects=False
        )

        # 5. STATUS VALIDATION

        if response.status_code != 200:

            raise HTTPException(
                status_code=502,
                detail={
                    "message": "Digialm server rejected request.",
                    "upstream_status": response.status_code,
                    "response_preview": response.text[:1000],
                    "requested_url": clean_url
                }
            )

        # 6. FILE SIZE VALIDATION

        if len(response.content) > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=413,
                detail="HTML file exceeds 10 MB."
            )

        if not response.content:
            raise HTTPException(
                status_code=502,
                detail="Digialm returned an empty response."
            )

        # 7. CONTENT TYPE VALIDATION

        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        if "text/html" not in content_type:
            raise HTTPException(
                status_code=502,
                detail="Digialm did not return an HTML document."
            )

        return response.content

    except HTTPException:
        raise

    except requests.RequestException as error:
        raise HTTPException(
            status_code=502,
            detail=f"Digialm connection failed: {str(error)}"
        )

    finally:
        session.close()


# ==================================================
# COMMON ANALYSIS FUNCTION
# ==================================================

def analyze_content(html, source):

    try:

        questions = evaluate_html(html)

        result = create_result(
            questions,
            source
        )

        return {
            "success": True,
            "message": "Answer key analyzed successfully.",
            "data": result
        }

    except ValueError as error:

        raise HTTPException(
            status_code=422,
            detail=str(error)
        )

    except HTTPException:
        raise

    except Exception as error:

        raise HTTPException(
            status_code=500,
            detail=f"Analysis failed: {error}"
        )


# ==================================================
# GET: ANALYZE DIGIALM URL
# ==================================================

@router.get("/url")
def analyze_url(

    url: str = Query(
        ...,
        description="Complete RRB Digialm answer key URL"
    )

):

    html = fetch_html(url)

    return analyze_content(
        html,
        source=url
    )


# ==================================================
# POST: UPLOAD HTML FILE
# ==================================================

@router.post("/file")
async def analyze_file(

    file: UploadFile = File(
        ...,
        description="Upload Digialm HTML file"
    )

):

    filename = file.filename or ""

    if not filename.lower().endswith((".html", ".htm")):
        raise HTTPException(
            status_code=400,
            detail="Only .html and .htm files are supported."
        )

    html = await file.read(MAX_FILE_SIZE + 1)

    if len(html) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="Maximum file size is 10 MB."
        )

    if not html:
        raise HTTPException(
            status_code=400,
            detail="Uploaded HTML file is empty."
        )

    return analyze_content(
        html,
        source=filename
    )


# ==================================================
# POST: HTML THROUGH JSON
# ==================================================

class HTMLRequest(BaseModel):

    html: str = Field(
        ...,
        min_length=1,
        description="Complete Digialm HTML source"
    )


@router.post("/html")
def analyze_html(request: HTMLRequest):

    if len(request.html.encode("utf-8")) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="HTML content exceeds 10 MB."
        )

    return analyze_content(
        request.html,
        source="JSON HTML input"
    )


# ==================================================
# GET: DOWNLOAD CSV
# ==================================================

@router.get("/csv")
def download_csv(

    url: str = Query(
        ...,
        description="Digialm answer key URL"
    )

):

    html = fetch_html(url)

    questions = evaluate_html(html)

    output = io.StringIO()

    fields = [
        "question_id",
        "section",
        "question",
        "your_answer",
        "correct_answer",
        "result",
        "marks"
    ]

    writer = csv.DictWriter(
        output,
        fieldnames=fields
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
            "Content-Disposition":
                "attachment; filename=rrb_result.csv"
        }
    )
