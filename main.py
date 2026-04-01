#!/usr/bin/env python3
"""
slipper2 — Automated GnuCash data entry from scanned till slips.

Usage
-----
    python main.py                      # process all PDFs in pdf-scans/
    python main.py receipt.pdf           # process a single PDF
    python main.py --skip-ocr           # re-export from cached JSON
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

import config
from pdf_converter import load_all_pdfs, pdf_to_images
from slip_segmenter import detect_and_crop_slips
from ollama_extractor import extract_slip_data, SlipData, LineItem
from gnucash_formatter import slips_to_csv


def process_pdfs(pdf_paths: list[Path] | None = None) -> list[SlipData]:
    """
    Full pipeline: PDF → page images → slip crops → Ollama → SlipData list.
    """
    if pdf_paths:
        pdf_pages = [(p, pdf_to_images(p)) for p in pdf_paths]
    else:
        pdf_pages = load_all_pdfs()

    if not pdf_pages:
        print("No PDF files found in", config.PDF_INPUT_DIR)
        return []

    all_crops: list[Path] = []

    print("\n── Segmenting slips ──")
    for pdf_path, pages in pdf_pages:
        for page_idx, page_img in enumerate(pages):
            label = f"{pdf_path.stem}_p{page_idx}"
            crops = detect_and_crop_slips(page_img, page_label=label)
            print(f"  {label}: {len(crops)} slip(s)")
            all_crops.extend(crops)

    print(f"\n── Extracting data via Ollama ({config.OLLAMA_MODEL}) ──")
    slips: list[SlipData] = []
    for idx, crop_path in enumerate(all_crops, 1):
        print(f"  [{idx}/{len(all_crops)}] {crop_path.name} …", end=" ", flush=True)
        slip = extract_slip_data(crop_path)
        slips.append(slip)
        print(f"→ {slip.vendor}  {slip.currency} {slip.total_amount}")

    # Cache extracted data as JSON for re-runs without Ollama
    _save_cache(slips)

    return slips


def _save_cache(slips: list[SlipData]) -> None:
    cache_path = config.OUTPUT_DIR / "extracted_slips.json"
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    data = []
    for s in slips:
        data.append({
            "date": s.date,
            "vendor": s.vendor,
            "total_amount": s.total_amount,
            "currency": s.currency,
            "items": [{"name": it.name, "price": it.price} for it in s.items],
            "source_file": s.source_file,
        })
    cache_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"  Cached → {cache_path}")


def _load_cache() -> list[SlipData]:
    cache_path = config.OUTPUT_DIR / "extracted_slips.json"
    if not cache_path.exists():
        print(f"Cache not found: {cache_path}")
        sys.exit(1)
    raw = json.loads(cache_path.read_text(encoding="utf-8"))
    slips = []
    for entry in raw:
        items = [LineItem(name=it["name"], price=it["price"]) for it in entry.get("items", [])]
        slips.append(SlipData(
            date=entry["date"],
            vendor=entry["vendor"],
            total_amount=entry["total_amount"],
            currency=entry["currency"],
            items=items,
            source_file=entry.get("source_file", ""),
        ))
    return slips


def cleanup_temp() -> None:
    """Remove temporary crop images."""
    if config.TEMP_CROPS_DIR.exists():
        shutil.rmtree(config.TEMP_CROPS_DIR)
        print("  Cleaned temp crops.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Till-slip → GnuCash CSV pipeline")
    parser.add_argument("pdfs", nargs="*", help="PDF file(s) to process (default: all in pdf-scans/)")
    parser.add_argument("--skip-ocr", action="store_true", help="Skip OCR, re-export from cached JSON")
    parser.add_argument("--keep-crops", action="store_true", help="Don't delete temp crop images")
    parser.add_argument("--output", "-o", type=Path, default=None, help="Output CSV path")
    args = parser.parse_args()

    if args.skip_ocr:
        print("── Loading cached extraction data ──")
        slips = _load_cache()
    else:
        pdf_paths = [Path(p) for p in args.pdfs] if args.pdfs else None
        slips = process_pdfs(pdf_paths)

    if not slips:
        print("Nothing to export.")
        return

    print("\n── Generating GnuCash CSV ──")
    csv_path = slips_to_csv(slips, output_path=args.output)
    print(f"  Done! Import {csv_path} into GnuCash.\n")

    if not args.keep_crops:
        cleanup_temp()


if __name__ == "__main__":
    main()
