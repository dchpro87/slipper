"""
Send cropped till-slip images to a local Ollama vision model and
extract structured JSON data.
"""
import base64
import json
import re
from pathlib import Path
from dataclasses import dataclass, field

import ollama as _ollama

import config

# ── Data classes ─────────────────────────────────────────────────────

@dataclass
class LineItem:
    name: str
    price: float


@dataclass
class SlipData:
    date: str  # ISO-8601 or best effort
    vendor: str
    total_amount: float
    currency: str
    items: list[LineItem] = field(default_factory=list)
    source_file: str = ""


# ── Extraction prompt ────────────────────────────────────────────────

EXTRACTION_PROMPT = """\
You are an OCR and data-extraction assistant.

Analyse the till slip / receipt in this image and return **only** a single,
strictly valid JSON object — no markdown fences, no commentary, no extra text.

The JSON must have exactly these keys:

{
  "date": "<YYYY-MM-DD or best guess>",
  "vendor": "<store or vendor name>",
  "total_amount": <number — the final total paid>,
  "currency": "<ISO 4217 code, e.g. ZAR, USD>",
  "items": [
    {"name": "<item description>", "price": <number>},
    ...
  ]
}

Rules:
- All prices must be plain numbers (no currency symbols).
- If the date is ambiguous, prefer DD/MM/YYYY interpretation.
- If a field cannot be determined, use null.
- Do NOT wrap your answer in ```json``` or any other formatting.
- Return ONLY the JSON object, nothing else.
"""


# ── Core function ────────────────────────────────────────────────────

def extract_slip_data(image_path: Path) -> SlipData:
    """
    Send *image_path* to the Ollama vision model and parse the response
    into a SlipData instance.
    """
    client = _ollama.Client(host=config.OLLAMA_HOST, timeout=config.OLLAMA_TIMEOUT)

    with open(image_path, "rb") as f:
        image_bytes = f.read()

    image_b64 = base64.b64encode(image_bytes).decode("utf-8")

    response = client.chat(
        model=config.OLLAMA_MODEL,
        messages=[
            {
                "role": "user",
                "content": EXTRACTION_PROMPT,
                "images": [image_b64],
            }
        ],
    )

    raw_text: str = response["message"]["content"]
    parsed = _parse_json_response(raw_text)

    items = [
        LineItem(name=it.get("name", "Unknown"), price=float(it.get("price", 0)))
        for it in parsed.get("items", [])
        if isinstance(it, dict)
    ]

    return SlipData(
        date=parsed.get("date") or "1970-01-01",
        vendor=parsed.get("vendor") or "Unknown",
        total_amount=float(parsed.get("total_amount") or 0),
        currency=parsed.get("currency") or "ZAR",
        items=items,
        source_file=str(image_path),
    )


def _parse_json_response(text: str) -> dict:
    """
    Best-effort extraction of a JSON object from the LLM response.

    Handles common problems:
    - Leading/trailing markdown fences
    - Extra prose before/after the JSON
    """
    # Strip markdown code fences if present
    text = re.sub(r"^```(?:json)?", "", text.strip(), flags=re.MULTILINE)
    text = re.sub(r"```$", "", text.strip(), flags=re.MULTILINE)

    # Try direct parse first
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Try to find the first { ... } block
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass

    print(f"  [WARN] Could not parse LLM response as JSON:\n{text[:300]}")
    return {}
