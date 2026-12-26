
# app/routers/analysis.py

import csv
import io
import ipaddress
import socket

import requests

from urllib.parse import urlparse

from fastapi import (
    APIRouter,
    HTTPException,
    UploadFile,
    File,
    Query
)

from fastapi.responses import StreamingResponse

from pydantic import BaseModel, Field

from app.core.config import (
    ALLOWED_HOST,
    HEADERS,
    REQUEST_TIMEOUT,
    MAX_FILE_SIZE
)

from app.services.checker import (
    evaluate_html,
    create_result
)


router = APIRouter(
    prefix="/analyze",
    tags=["RRB Marks Analysis"]
)


# ==================================================
# URL VALIDATION AND FETCHING
# ==================================================

def fetch_html(url):

    parsed = urlparse(url)

    if parsed.scheme != "https":

        raise HTTPException(
            status_code=400,
            detail="Only HTTPS URLs are allowed."
        )

    if parsed.hostname != ALLOWED_HOST:

        raise HTTPException(
            status_code=400,
            detail=f"Only {ALLOWED_HOST} URLs are supported."
        )

    try:

        addresses = socket.getaddrinfo(
            parsed.hostname,
            443,
            type=socket.SOCK_STREAM
        )

        for address in addresses:

            ip = ipaddress.ip_address(address[4][0])

            if not ip.is_global:

                raise HTTPException(
                    status_code=400,
                    detail="Invalid public server address."
                )

        response = requests.get(
            url,
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT,
            allow_redirects=False
        )

        response.raise_for_status()

        if len(response.content) > MAX_FILE_SIZE:

            raise HTTPException(
                status_code=413,
                detail="HTML file exceeds 10 MB."
            )

        return response.content

    except HTTPException:
        raise

    except requests.RequestException as error:

        raise HTTPException(
            status_code=502,
            detail=f"Could not fetch answer key: {error}"
        )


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
