"""
Streamlit web UI for slipper2.

Run with:  streamlit run app.py
"""
import io
import tempfile
from pathlib import Path

import streamlit as st
from PIL import Image

import config
from pdf_converter import pdf_to_images
from slip_segmenter import detect_and_crop_slips
from ollama_extractor import extract_slip_data, SlipData, LineItem
from gnucash_formatter import slips_to_csv, resolve_account

# ── Page config ──────────────────────────────────────────────────────
st.set_page_config(page_title="Slipper2 – Till Slip → GnuCash", layout="wide")
st.title("🧾 Slipper2")
st.caption("Scan till slips → extract data → export GnuCash CSV")

# ── Session state defaults ───────────────────────────────────────────
if "crops" not in st.session_state:
    st.session_state.crops = []          # list[Path]
if "crop_images" not in st.session_state:
    st.session_state.crop_images = []    # list[PIL.Image] for display
if "slips" not in st.session_state:
    st.session_state.slips = []          # list[dict]  (editable copies)
if "step" not in st.session_state:
    st.session_state.step = "upload"     # upload | review_crops | review_data | export


# ── Sidebar – settings ──────────────────────────────────────────────
with st.sidebar:
    st.header("⚙️ Settings")

    ollama_model = st.text_input("Ollama model", value=config.OLLAMA_MODEL)
    ollama_host = st.text_input("Ollama host", value=config.OLLAMA_HOST)
    source_account = st.text_input("Source account", value=config.SOURCE_ACCOUNT)
    default_expense = st.text_input("Default expense account", value=config.DEFAULT_EXPENSE_ACCOUNT)

    st.divider()
    st.subheader("Vendor → Account map")
    vendor_map_text = st.text_area(
        "One per line: keyword = Account",
        value="\n".join(f"{k} = {v}" for k, v in config.VENDOR_ACCOUNT_MAP.items()),
        height=200,
    )

    # Parse vendor map back
    def _parse_vendor_map(text: str) -> dict[str, str]:
        m = {}
        for line in text.strip().splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                m[k.strip().lower()] = v.strip()
        return m

    vendor_map = _parse_vendor_map(vendor_map_text)

    # Apply overrides to config so downstream modules pick them up
    config.OLLAMA_MODEL = ollama_model
    config.OLLAMA_HOST = ollama_host
    config.SOURCE_ACCOUNT = source_account
    config.DEFAULT_EXPENSE_ACCOUNT = default_expense
    config.VENDOR_ACCOUNT_MAP = vendor_map


# ── Helper: resolve account with current sidebar settings ────────────
def _resolve_account_for(vendor: str) -> str:
    vendor_lower = vendor.lower()
    for keyword, account in vendor_map.items():
        if keyword in vendor_lower:
            return account
    return default_expense


# =====================================================================
# STEP 1 – Upload PDFs
# =====================================================================
st.header("1 · Upload PDF scans")
uploaded_files = st.file_uploader(
    "Drop one or more A4 PDF scans of till slips",
    type=["pdf"],
    accept_multiple_files=True,
)

if uploaded_files and st.button("🔍 Segment slips", type="primary"):
    st.session_state.crops = []
    st.session_state.crop_images = []
    st.session_state.slips = []

    config.TEMP_CROPS_DIR.mkdir(parents=True, exist_ok=True)

    progress = st.progress(0, text="Converting PDFs…")
    total_pages = 0

    for file_idx, uploaded in enumerate(uploaded_files):
        # Write to a temp file so pdf2image can read it
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(uploaded.read())
            tmp_path = Path(tmp.name)

        pages = pdf_to_images(tmp_path)
        total_pages += len(pages)

        for page_idx, page_img in enumerate(pages):
            progress.progress(
                (file_idx + 1) / len(uploaded_files),
                text=f"Segmenting {uploaded.name} p{page_idx + 1}…",
            )
            label = f"{Path(uploaded.name).stem}_p{page_idx}"
            crop_paths = detect_and_crop_slips(page_img, page_label=label)

            for cp in crop_paths:
                st.session_state.crops.append(cp)
                st.session_state.crop_images.append(Image.open(cp))

        tmp_path.unlink(missing_ok=True)

    progress.empty()
    n = len(st.session_state.crops)
    st.success(f"Found **{n}** slip(s) across {total_pages} page(s).")
    st.session_state.step = "review_crops"


# =====================================================================
# STEP 2 – Review cropped slips
# =====================================================================
if st.session_state.crop_images:
    st.header("2 · Cropped slips")
    cols = st.columns(min(len(st.session_state.crop_images), 4))
    for idx, img in enumerate(st.session_state.crop_images):
        with cols[idx % len(cols)]:
            st.image(img, caption=st.session_state.crops[idx].name, use_container_width=True)

    if st.button("🤖 Extract data with Ollama", type="primary"):
        slips_data: list[dict] = []
        progress = st.progress(0, text="Sending to Ollama…")
        total = len(st.session_state.crops)

        for idx, crop_path in enumerate(st.session_state.crops):
            progress.progress(
                (idx + 1) / total,
                text=f"[{idx + 1}/{total}] Analysing {crop_path.name}…",
            )
            try:
                slip = extract_slip_data(crop_path)
                slips_data.append({
                    "date": slip.date,
                    "vendor": slip.vendor,
                    "total_amount": slip.total_amount,
                    "currency": slip.currency,
                    "items": [{"name": it.name, "price": it.price} for it in slip.items],
                    "source_file": str(crop_path),
                    "account": _resolve_account_for(slip.vendor),
                })
            except Exception as exc:
                st.error(f"Failed on {crop_path.name}: {exc}")
                slips_data.append({
                    "date": "1970-01-01",
                    "vendor": "ERROR",
                    "total_amount": 0,
                    "currency": "ZAR",
                    "items": [],
                    "source_file": str(crop_path),
                    "account": default_expense,
                })

        progress.empty()
        st.session_state.slips = slips_data
        st.session_state.step = "review_data"
        st.rerun()


# =====================================================================
# STEP 3 – Review & edit extracted data
# =====================================================================
if st.session_state.slips:
    st.header("3 · Review & edit extracted data")

    for idx, slip in enumerate(st.session_state.slips):
        with st.expander(f"Slip {idx + 1}: {slip['vendor']} — {slip['currency']} {slip['total_amount']}", expanded=True):
            c1, c2, c3, c4 = st.columns(4)
            slip["date"] = c1.text_input("Date", value=slip["date"], key=f"date_{idx}")
            slip["vendor"] = c2.text_input("Vendor", value=slip["vendor"], key=f"vendor_{idx}")
            slip["total_amount"] = c3.number_input(
                "Total", value=float(slip["total_amount"]), format="%.2f", key=f"total_{idx}"
            )
            slip["currency"] = c4.text_input("Currency", value=slip["currency"], key=f"curr_{idx}")
            slip["account"] = st.text_input(
                "GnuCash account", value=slip.get("account", default_expense), key=f"acct_{idx}"
            )

            st.markdown("**Line items**")
            items_to_keep = []
            for item_idx, item in enumerate(slip["items"]):
                ic1, ic2, ic3 = st.columns([4, 2, 1])
                new_name = ic1.text_input("Item", value=item["name"], key=f"iname_{idx}_{item_idx}", label_visibility="collapsed")
                new_price = ic2.number_input("Price", value=float(item["price"]), format="%.2f", key=f"iprice_{idx}_{item_idx}", label_visibility="collapsed")
                remove = ic3.checkbox("🗑️", key=f"irem_{idx}_{item_idx}")
                if not remove:
                    items_to_keep.append({"name": new_name, "price": new_price})
            slip["items"] = items_to_keep

            # Add item button
            if st.button("➕ Add item", key=f"add_item_{idx}"):
                slip["items"].append({"name": "New item", "price": 0.0})
                st.rerun()

    # ─────────────────────────────────────────────────────────────────
    # STEP 4 – Export
    # ─────────────────────────────────────────────────────────────────
    st.header("4 · Export")

    if st.button("📄 Generate GnuCash CSV", type="primary"):
        # Convert edited dicts back to SlipData
        final_slips: list[SlipData] = []
        for slip in st.session_state.slips:
            items = [LineItem(name=it["name"], price=it["price"]) for it in slip["items"]]
            final_slips.append(SlipData(
                date=slip["date"],
                vendor=slip["vendor"],
                total_amount=slip["total_amount"],
                currency=slip["currency"],
                items=items,
                source_file=slip.get("source_file", ""),
            ))

        csv_path = slips_to_csv(final_slips)

        csv_bytes = csv_path.read_bytes()
        st.download_button(
            label="⬇️ Download CSV",
            data=csv_bytes,
            file_name="gnucash_import.csv",
            mime="text/csv",
        )
        st.success(f"Generated {len(final_slips)} transaction(s). Click above to download.")
