"""
Centralised configuration for slipper2.
"""
from pathlib import Path

# ── Paths ────────────────────────────────────────────────────────────
PDF_INPUT_DIR = Path("pdf-scans")
TEMP_CROPS_DIR = Path("temp-crops")
OUTPUT_DIR = Path("output")

# ── pdf2image / Poppler ─────────────────────────────────────────────
PDF_DPI = 300  # render resolution for scanned pages

# ── OpenCV slip detection ────────────────────────────────────────────
# Minimum contour area as a fraction of the full page area.
# Slips are usually > 5 % of the page; small blobs are noise.
MIN_SLIP_AREA_RATIO = 0.05
# Gaussian blur kernel size (must be odd)
BLUR_KERNEL = (5, 5)
# Canny edge-detection thresholds
CANNY_LOW = 50
CANNY_HIGH = 150
# Dilation iterations to close gaps in edges
DILATE_ITERATIONS = 3

# ── Ollama ───────────────────────────────────────────────────────────
OLLAMA_HOST = "http://localhost:11434"
OLLAMA_MODEL = "llava"  # or "bakllava"
OLLAMA_TIMEOUT = 120  # seconds

# ── GnuCash account mapping ─────────────────────────────────────────
# vendor name (lower-cased substring) → GnuCash account path
VENDOR_ACCOUNT_MAP: dict[str, str] = {
    "woolworths": "Expenses:Groceries",
    "checkers": "Expenses:Groceries",
    "pick n pay": "Expenses:Groceries",
    "spar": "Expenses:Groceries",
    "dischem": "Expenses:Health:Pharmacy",
    "clicks": "Expenses:Health:Pharmacy",
    "engen": "Expenses:Transport:Fuel",
    "shell": "Expenses:Transport:Fuel",
    "sasol": "Expenses:Transport:Fuel",
}
DEFAULT_EXPENSE_ACCOUNT = "Expenses:Miscellaneous"
SOURCE_ACCOUNT = "Assets:Current Account"
