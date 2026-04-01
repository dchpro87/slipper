"""
Map extracted slip data to GnuCash accounts and export as
GnuCash-importable CSV (split-transaction format).

GnuCash CSV import columns
--------------------------
Date, Transaction ID, Number, Description, Notes, Memo,
Full Account Name, Deposit, Withdrawal, Balance

For split transactions every row after the first for the same
transaction omits Date / Description and fills only Account / Amount.
"""
import csv
from pathlib import Path

import config
from ollama_extractor import SlipData


def resolve_account(slip: SlipData) -> str:
    """Map the vendor name to a GnuCash expense account."""
    vendor_lower = slip.vendor.lower()
    for keyword, account in config.VENDOR_ACCOUNT_MAP.items():
        if keyword in vendor_lower:
            return account
    return config.DEFAULT_EXPENSE_ACCOUNT


def _build_simple_rows(slip: SlipData, account: str) -> list[list[str]]:
    """Single-line transaction (no item split)."""
    return [
        [
            slip.date,                # Date
            "",                       # Transaction ID
            "",                       # Number
            slip.vendor,              # Description
            f"Source: {slip.source_file}",  # Notes
            "",                       # Memo
            config.SOURCE_ACCOUNT,    # Full Account Name (withdrawal side)
            "",                       # Deposit
            f"{slip.total_amount:.2f}",  # Withdrawal
            "",                       # Balance
        ],
        [
            "",                       # Date  (split continuation)
            "",                       # Transaction ID
            "",                       # Number
            "",                       # Description
            "",                       # Notes
            "",                       # Memo
            account,                  # Full Account Name (expense side)
            f"{slip.total_amount:.2f}",  # Deposit
            "",                       # Withdrawal
            "",                       # Balance
        ],
    ]


def _build_split_rows(slip: SlipData, account: str) -> list[list[str]]:
    """
    Multi-split transaction: the source account is debited for the total,
    and each line item gets its own expense split.
    """
    rows: list[list[str]] = []

    # First row: the debit from the source (bank) account
    rows.append([
        slip.date,
        "",
        "",
        slip.vendor,
        f"Source: {slip.source_file}",
        "",
        config.SOURCE_ACCOUNT,
        "",
        f"{slip.total_amount:.2f}",
        "",
    ])

    # One split row per line item
    for item in slip.items:
        rows.append([
            "",
            "",
            "",
            "",
            "",
            item.name,               # Memo carries the item description
            account,
            f"{item.price:.2f}",
            "",
            "",
        ])

    # If items don't sum to total, add a rounding / unmatched row
    items_sum = sum(it.price for it in slip.items)
    diff = round(slip.total_amount - items_sum, 2)
    if abs(diff) > 0.01:
        rows.append([
            "",
            "",
            "",
            "",
            "",
            "Rounding / unmatched",
            account,
            f"{diff:.2f}",
            "",
            "",
        ])

    return rows


def slips_to_csv(slips: list[SlipData], output_path: Path | None = None) -> Path:
    """
    Write *slips* to a GnuCash-importable CSV file.

    If a slip has more than one line item the transaction is written in
    split format; otherwise a simple two-line transaction is used.
    """
    output_path = output_path or (config.OUTPUT_DIR / "gnucash_import.csv")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    header = [
        "Date", "Transaction ID", "Number", "Description",
        "Notes", "Memo", "Full Account Name",
        "Deposit", "Withdrawal", "Balance",
    ]

    all_rows: list[list[str]] = []
    for slip in slips:
        account = resolve_account(slip)
        if len(slip.items) > 1:
            all_rows.extend(_build_split_rows(slip, account))
        else:
            all_rows.extend(_build_simple_rows(slip, account))

    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(all_rows)

    print(f"  Wrote {len(slips)} transaction(s) → {output_path}")
    return output_path
