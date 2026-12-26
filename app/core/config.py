
"""Runtime configuration for the RRB marks checker API."""

import os

APP_NAME = "RRB Digialm Marks Checker"
APP_VERSION = "1.0.0"

# Default marking scheme
CORRECT_MARK = 1.0
NEGATIVE_MARK = 1 / 3

REQUEST_TIMEOUT = 30
MAX_FILE_SIZE = 10 * 1024 * 1024

ALLOWED_HOST = "rrb.digialm.com"

# Set this to a comma-separated list when deploying the frontend elsewhere.
# Local development and the SarkariUjala production site are allowed by default.
CORS_ORIGINS = tuple(
    origin.strip()
    for origin in os.getenv(
        "RRB_CORS_ORIGINS",
        "http://localhost:5500,http://127.0.0.1:5500,"
        "https://sarkariujala.com,https://www.sarkariujala.com",
    ).split(",")
    if origin.strip()
)

# A persistent mounted directory can be configured for hosted deployments.
SAVED_HTML_DIR = os.getenv("RRB_HTML_SAVE_DIR")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
    )
}
