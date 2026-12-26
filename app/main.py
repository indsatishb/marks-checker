
# app/main.py

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import (
    APP_NAME,
    APP_VERSION,
    CORS_ORIGINS,
)

from app.routers.analysis import router as analysis_router


app = FastAPI(

    title=APP_NAME,

    description="""
    RRB Digialm Answer Key Marks Checker API.

    Features:
    - Analyze Digialm answer key URLs
    - Upload HTML answer keys
    - Correct / Wrong / Skipped detection
    - Section-wise marks calculation
    - Question-wise answer analysis
    - Negative marking
    - CSV report download
    """,

    version=APP_VERSION

)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(CORS_ORIGINS),
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

# ==================================================
# ROUTERS
# ==================================================

app.include_router(analysis_router)


# ==================================================
# HOME
# ==================================================

@app.get("/", tags=["General"])
def home():

    return {

        "success": True,

        "message": "RRB Marks Checker API is running",

        "version": APP_VERSION,

        "documentation": "/docs",

        "endpoints": {

            "health": "/health",

            "analyze_url": "/analyze/url",

            "analyze_file": "/analyze/file",

            "analyze_html": "/analyze/html",

            "download_csv": "/analyze/csv",
            "download_html": "/download-html",
            "analyze_saved_html": "/analyze-saved/{filename}",
            "download_saved_html": "/saved-html/{filename}",
            "download_and_analyze": "/download-and-analyze"

        }

    }


# ==================================================
# HEALTH CHECK
# ==================================================

@app.get("/health", tags=["General"])
def health():

    return {

        "success": True,

        "status": "healthy",

        "service": APP_NAME,

        "version": APP_VERSION

    }
