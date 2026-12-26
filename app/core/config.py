
# app/core/config.py

APP_NAME = "RRB Digialm Marks Checker"
APP_VERSION = "1.0.0"

# Default marking scheme
CORRECT_MARK = 1.0
NEGATIVE_MARK = 1 / 3

REQUEST_TIMEOUT = 30
MAX_FILE_SIZE = 10 * 1024 * 1024

ALLOWED_HOST = "rrb.digialm.com"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
    )
}
