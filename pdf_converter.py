"""
Convert PDF pages to PIL Images using pdf2image / Poppler.
"""
from pathlib import Path

from pdf2image import convert_from_path
from PIL import Image

import config


def pdf_to_images(pdf_path: Path) -> list[Image.Image]:
    """Return a list of PIL Images, one per page of *pdf_path*."""
    return convert_from_path(str(pdf_path), dpi=config.PDF_DPI)


def load_all_pdfs(directory: Path | None = None) -> list[tuple[Path, list[Image.Image]]]:
    """
    Scan *directory* for PDF files and convert each to images.

    Returns a list of (pdf_path, [page_images]) tuples.
    """
    directory = directory or config.PDF_INPUT_DIR
    results: list[tuple[Path, list[Image.Image]]] = []
    for pdf_file in sorted(directory.glob("*.pdf")):
        pages = pdf_to_images(pdf_file)
        results.append((pdf_file, pages))
        print(f"  [{pdf_file.name}] → {len(pages)} page(s)")
    return results
