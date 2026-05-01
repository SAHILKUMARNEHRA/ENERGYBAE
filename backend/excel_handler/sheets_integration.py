"""
Google Sheets integration — writes extracted bill data to the shared Google Sheet.

Each new consumer gets their own section stacked vertically.
Does NOT overwrite formulas — writes only into non-formula input cells.
"""

import logging
import base64
import json
import os
import random
import re
import tempfile
import time
from typing import Optional
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

from config import settings

SHEET_ID = settings.GOOGLE_SHEET_ID
SHEET_URL = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit"
PROJECT_ROOT = Path(__file__).parent.parent.parent

# Try multiple possible credential locations
CREDS_PATHS = [
    PROJECT_ROOT / "credentials" / "service_account.json",
    PROJECT_ROOT.parent / "solar-bill-automation:credentials:service_account.json",
]

ROW_GAP = 10

_CREDS_TMP_PATH: Optional[str] = None

HEADER_DATA_ROWS = {
    "consumer_name": 1,
    "consumer_number": 2,
    "fixed_charges": 3,
    "sanctioned_load": 4,
    "connection_type": 5,
    "meter_number": 6,
    "solar_panel": 7,
}
TABLE_HEADER_ROW = 8
DATA_START_ROW = 9
DEFAULT_EXTRA_ROWS = 6

MONTHS_ORDER = [
    "February 2025", "March 2025", "April 2025", "May 2025",
    "June 2025", "July 2025", "August 2025", "September 2025",
    "October 2025", "November 2025", "December 2025", "January 2026",
]


def _find_creds():
    """Find the service account JSON file."""
    for p in CREDS_PATHS:
        if p.exists():
            return str(p)
    global _CREDS_TMP_PATH
    if _CREDS_TMP_PATH and Path(_CREDS_TMP_PATH).exists():
        return _CREDS_TMP_PATH
    raw = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON")
    b64 = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON_B64") or os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON_BASE64")
    if not raw and not b64:
        return None
    try:
        if b64:
            raw = base64.b64decode(b64).decode("utf-8")
        json.loads(raw)
        tmp_path = Path(tempfile.gettempdir()) / "service_account.json"
        tmp_path.write_text(raw, encoding="utf-8")
        os.chmod(tmp_path, 0o600)
        _CREDS_TMP_PATH = str(tmp_path)
        return _CREDS_TMP_PATH
    except Exception:
        return None
    return None


def _col_letter(n):
    """Convert column number (1-based) to letter(s). 1=A, 27=AA."""
    result = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        result = chr(65 + rem) + result
    return result


def _normalize_month(month_str):
    """Normalize month string to standard format."""
    if not month_str:
        return None
    month_str = month_str.strip()
    for m in MONTHS_ORDER:
        if m.lower() == month_str.lower():
            return m
    for fmt in ["%B %Y", "%b %Y", "%m/%Y", "%Y-%m", "%m-%Y", "%d-%m-%Y", "%d/%m/%Y"]:
        try:
            dt = datetime.strptime(month_str, fmt)
            return dt.strftime("%B %Y")
        except ValueError:
            continue
    match = re.match(r'^(\d{1,2})[/\-.](\d{4})$', month_str)
    if match:
        m, y = int(match.group(1)), match.group(2)
        if 1 <= m <= 12:
            return datetime(int(y), m, 1).strftime("%B %Y")
    return None


def _block_height_rows() -> int:
    return DATA_START_ROW + len(MONTHS_ORDER) - 1 + DEFAULT_EXTRA_ROWS


def _digits_only(s: str) -> str:
    return re.sub(r"\D+", "", str(s or ""))


def _norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip().lower())


def _detect_template_start_col(ws, template_start_row: int) -> int:
    try:
        header_row = template_start_row + TABLE_HEADER_ROW - 1
        vals = ws.get(f"A{header_row}:Z{header_row}", value_render_option="UNFORMATTED_VALUE")
        row = vals[0] if vals else []
        for i, v in enumerate(row, start=1):
            s = str(v or "").strip().lower()
            s = re.sub(r"[^a-z0-9]+", "", s)
            if s in ("srno", "srnumber", "sr"):
                return i
        for i, v in enumerate(row, start=1):
            if str(v or "").strip().lower().startswith("sr"):
                return i
    except Exception:
        pass
    return 1


def _detect_block_end_col(ws, template_start_row: int, start_col: int) -> int:
    try:
        header_row = template_start_row + TABLE_HEADER_ROW - 1
        vals = ws.get(f"A{header_row}:Z{header_row}", value_render_option="UNFORMATTED_VALUE")
        row = vals[0] if vals else []
        last = start_col
        for i, v in enumerate(row, start=1):
            if i < start_col:
                continue
            if str(v).strip() != "":
                last = i
        return max(last, start_col)
    except Exception:
        return start_col


def _detect_slot_value_cols(ws, template_start_row: int, start_col: int, end_col: int) -> list[int]:
    try:
        row_idx = template_start_row + HEADER_DATA_ROWS["consumer_name"] - 1
        vals = ws.get(f"{_col_letter(start_col)}{row_idx}:{_col_letter(end_col)}{row_idx}", value_render_option="UNFORMATTED_VALUE")
        row = vals[0] if vals else []
        cols = []
        for off, v in enumerate(row, start=0):
            if str(v).strip() == "":
                continue
            abs_col = start_col + off
            if abs_col == start_col:
                continue
            cols.append(abs_col)
        cols = sorted(set(cols))
        return cols[:2]
    except Exception:
        return []


def _detect_slot_month_cols(ws, template_start_row: int, start_col: int, end_col: int) -> list[int]:
    try:
        header_row = template_start_row + TABLE_HEADER_ROW - 1
        vals = ws.get(f"{_col_letter(start_col)}{header_row}:{_col_letter(end_col)}{header_row}", value_render_option="UNFORMATTED_VALUE")
        row = vals[0] if vals else []
        cols = []
        for off, v in enumerate(row, start=0):
            if str(v).strip().lower() == "month":
                cols.append(start_col + off)
        return cols[:2]
    except Exception:
        return []


def _detect_block_height(ws, template_start_row: int, start_col: int, end_col: int) -> int:
    default_h = _block_height_rows()
    try:
        max_scan = min(ws.row_count, template_start_row + 200)
        vals = ws.get(
            f"{_col_letter(start_col)}{template_start_row}:{_col_letter(end_col)}{max_scan}",
            value_render_option="UNFORMATTED_VALUE",
        )
        last_hit = 0
        targets = {"solar capacity", "number of panels"}
        for i, row in enumerate(vals, start=template_start_row):
            for cell in row:
                s = str(cell or "").strip().lower()
                if s in targets:
                    last_hit = max(last_hit, i)
        if last_hit:
            return max(last_hit - template_start_row + 1, default_h)
    except Exception:
        pass
    return default_h


def _find_consumer_column(ws, consumer_number):
    """
    Find the starting column of an existing consumer section.
    Scans row 2 (consumer number row) for a matching consumer number.
    Returns the column number (1-based) or None if not found.
    """
    try:
        row2 = ws.row_values(2)
        target = str(consumer_number).strip()
        for i, val in enumerate(row2):
            if str(val).strip() == target:
                return i + 1  # 1-based
    except Exception:
        pass
    return None


def _find_block_starts(ws, label_col: int) -> list[int]:
    try:
        col = ws.col_values(label_col)
        starts = []
        for r, v in enumerate(col, start=1):
            if str(v).strip().lower() == "consumer name":
                starts.append(r)
        return starts
    except Exception:
        return []


def _find_existing_customer_slot(
    ws,
    consumer_number: str,
    consumer_name: str,
    label_col: int,
    slot_value_cols: list[int],
    slot_month_cols: list[int],
) -> Optional[tuple[int, int]]:
    target_num = _digits_only(consumer_number)
    target_name = _norm_text(consumer_name)
    if not target_num and not target_name:
        return None
    consumer_no_row_offset = HEADER_DATA_ROWS["consumer_number"] - 1
    consumer_name_row_offset = HEADER_DATA_ROWS["consumer_name"] - 1
    try:
        for slot_idx, value_col in enumerate(slot_value_cols):
            col_vals = ws.col_values(value_col)
            for r, v in enumerate(col_vals, start=1):
                if target_num and _digits_only(v) != target_num:
                    continue
                if not target_num and target_name and _norm_text(v) != target_name:
                    continue
                start_row = r - consumer_no_row_offset
                if start_row < 1:
                    continue
                month_col = slot_month_cols[slot_idx] if slot_idx < len(slot_month_cols) else None
                if not month_col:
                    continue
                header_row = start_row + TABLE_HEADER_ROW - 1
                a1 = f"{_col_letter(month_col)}{header_row}"
                hv = ws.acell(a1).value
                if _norm_text(hv) != "month":
                    continue
                return (start_row, slot_idx)
    except Exception:
        return None
    return None


def _find_next_vertical_start_row(ws, start_col: int, end_col: int, template_start_row: int, block_height: int) -> int:
    try:
        max_rows = ws.row_count
        a1 = f"{_col_letter(start_col)}{template_start_row}:{_col_letter(end_col)}{max_rows}"
        grid = ws.get(a1, value_render_option="UNFORMATTED_VALUE")
        last_nonempty = 0
        for i, row in enumerate(grid, start=template_start_row):
            if any(str(c).strip() != "" for c in row if c is not None):
                last_nonempty = i
        min_end = template_start_row + block_height - 1
        last_nonempty = max(last_nonempty, min_end)
        return last_nonempty + ROW_GAP + 1
    except Exception:
        return template_start_row + block_height + ROW_GAP


def _ensure_sheet_size(ws, needed_rows: int, needed_cols: int):
    try:
        do_resize = False
        new_rows = ws.row_count
        new_cols = ws.col_count
        if ws.row_count < needed_rows:
            new_rows = needed_rows
            do_resize = True
        if ws.col_count < needed_cols:
            new_cols = needed_cols
            do_resize = True
        if do_resize:
            ws.resize(rows=new_rows, cols=new_cols)
    except Exception as e:
        logger.warning(f"Could not resize sheet: {e}")


def _copy_template_block(sh, ws, template_start_row: int, start_col: int, end_col: int, block_height: int, dest_start_row: int):
    sh.batch_update(
        {
            "requests": [
                {
                    "copyPaste": {
                        "source": {
                            "sheetId": ws.id,
                            "startRowIndex": template_start_row - 1,
                            "endRowIndex": template_start_row - 1 + block_height,
                            "startColumnIndex": start_col - 1,
                            "endColumnIndex": end_col,
                        },
                        "destination": {
                            "sheetId": ws.id,
                            "startRowIndex": dest_start_row - 1,
                            "endRowIndex": dest_start_row - 1 + block_height,
                            "startColumnIndex": start_col - 1,
                            "endColumnIndex": end_col,
                        },
                        "pasteType": "PASTE_NORMAL",
                        "pasteOrientation": "NORMAL",
                    }
                }
            ]
        }
    )


def _is_retryable_error(e: Exception) -> bool:
    msg = str(e).lower()
    return (
        "429" in msg
        or "quota" in msg
        or "rate limit" in msg
        or "user rate limit exceeded" in msg
        or "503" in msg
        or "internal error" in msg
        or "backend error" in msg
    )


def _run_with_retries(fn, max_attempts: int = 5):
    last = None
    for attempt in range(max_attempts):
        try:
            return fn()
        except Exception as e:
            last = e
            if not _is_retryable_error(e) or attempt == max_attempts - 1:
                raise
            time.sleep((2 ** attempt) + random.random())
    raise last


async def update_google_sheet(bill_data, consumer_column=None):
    """
    Update the Google Sheet with extracted bill data.

    Logic:
    1. If this consumer already has a vertical section, update it in place
    2. If not, create a new section below the last section by copying the template block
    3. Never overwrites formulas — skips any cell that contains a formula
    """
    creds_path = _find_creds()
    if not creds_path:
        logger.warning("Service account JSON not found. Sheets update skipped.")
        return {"success": True, "sheet_url": SHEET_URL, "cells_updated": 0,
                "message": "Credentials not found"}

    try:
        import gspread

        logger.info("Connecting to Google Sheet...")
        gc = gspread.service_account(filename=creds_path)
        sh = gc.open_by_key(SHEET_ID)
        ws = sh.sheet1

        consumer_num = str(bill_data.consumer_number or "").strip()
        written = 0

        template_start_row = 1
        label_col_idx = _detect_template_start_col(ws, template_start_row)
        end_col_idx = _detect_block_end_col(ws, template_start_row, label_col_idx)
        block_height = _detect_block_height(ws, template_start_row, label_col_idx, end_col_idx)
        slot_value_cols = _detect_slot_value_cols(ws, template_start_row, label_col_idx, end_col_idx)
        slot_month_cols = _detect_slot_month_cols(ws, template_start_row, label_col_idx, end_col_idx)

        if not slot_value_cols:
            slot_value_cols = [label_col_idx + 2, label_col_idx + 6]
        if not slot_month_cols:
            slot_month_cols = [label_col_idx + 1, label_col_idx + 5]

        existing = _find_existing_customer_slot(
            ws,
            consumer_num,
            str(bill_data.consumer_name or ""),
            label_col_idx,
            slot_value_cols,
            slot_month_cols,
        )

        create_block = False
        if existing:
            start_row, slot_idx = existing
        else:
            start_row = _find_next_vertical_start_row(ws, start_col=label_col_idx, end_col=end_col_idx, template_start_row=template_start_row, block_height=block_height)
            slot_idx = 0
            create_block = True

        _ensure_sheet_size(ws, needed_rows=start_row + block_height - 1, needed_cols=end_col_idx)

        if create_block:
            _run_with_retries(
                lambda: _copy_template_block(sh, ws, template_start_row, label_col_idx, end_col_idx, block_height, start_row)
            )

        start_col = label_col_idx
        end_col = end_col_idx
        label_col = _col_letter(start_col)
        end_col_letter = _col_letter(end_col)

        block_a1 = f"{label_col}{start_row}:{end_col_letter}{start_row + block_height - 1}"
        formula_grid = ws.get(block_a1, value_render_option="FORMULA")
        value_grid = ws.get(block_a1, value_render_option="UNFORMATTED_VALUE")
        pending_updates = []

        def _grid_get(grid, r0, c0):
            if r0 < 0 or c0 < 0:
                return None
            if r0 >= len(grid):
                return None
            row = grid[r0]
            if c0 >= len(row):
                return None
            return row[c0]

        def write_cell(cell_ref, value, force=False):
            nonlocal written
            if value is None:
                return
            try:
                m = re.match(r"^([A-Z]+)(\d+)$", cell_ref)
                if not m:
                    return
                col_letters, row_s = m.group(1), m.group(2)
                abs_row = int(row_s)
                abs_col = 0
                for ch in col_letters:
                    abs_col = abs_col * 26 + (ord(ch) - 64)
                r0 = abs_row - start_row
                c0 = abs_col - start_col
                formula_val = _grid_get(formula_grid, r0, c0)
                if isinstance(formula_val, str) and formula_val.strip().startswith("="):
                    return
                if not force:
                    existing_val = _grid_get(value_grid, r0, c0)
                    if existing_val is not None and str(existing_val).strip() != "":
                        return
            except Exception:
                pass
            pending_updates.append({"range": cell_ref, "values": [[value]]})
            written += 1
            logger.info(f"  {cell_ref} = {value}")

        base_row = start_row - 1
        slot_value_col = slot_value_cols[slot_idx] if slot_idx < len(slot_value_cols) else (label_col_idx + 2 + slot_idx * 4)
        month_col = slot_month_cols[slot_idx] if slot_idx < len(slot_month_cols) else (label_col_idx + 1 + slot_idx * 4)
        units_col = month_col + 1
        amount_col = month_col + 2

        if create_block:
            for vcol in slot_value_cols:
                for rr in range(1, 6):
                    write_cell(f"{_col_letter(vcol)}{base_row + rr}", "", True)
            for mcol in slot_month_cols:
                ucol = mcol + 1
                acol = mcol + 2
                for i in range(len(MONTHS_ORDER)):
                    row = start_row + (DATA_START_ROW - 1) + i
                    write_cell(f"{_col_letter(ucol)}{row}", "", True)
                    write_cell(f"{_col_letter(acol)}{row}", "", True)

        if bill_data.consumer_name:
            write_cell(f"{_col_letter(slot_value_col)}{base_row + 1}", bill_data.consumer_name, True)
        if bill_data.consumer_number:
            write_cell(f"{_col_letter(slot_value_col)}{base_row + 2}", f"'{_digits_only(bill_data.consumer_number)}", True)
        if bill_data.fixed_charges is not None:
            write_cell(f"{_col_letter(slot_value_col)}{base_row + 3}", bill_data.fixed_charges, True)
        if bill_data.sanctioned_load_kw:
            write_cell(f"{_col_letter(slot_value_col)}{base_row + 4}", f"{bill_data.sanctioned_load_kw}KW", True)
        if bill_data.connection_type:
            write_cell(f"{_col_letter(slot_value_col)}{base_row + 5}", bill_data.connection_type, True)

        if bill_data.billing_month:
            month = _normalize_month(bill_data.billing_month)
            if month and month in MONTHS_ORDER:
                row = base_row + DATA_START_ROW + MONTHS_ORDER.index(month)
                if bill_data.units_consumed is not None:
                    write_cell(f"{_col_letter(units_col)}{row}", bill_data.units_consumed, True)
                if bill_data.bill_amount is not None:
                    write_cell(f"{_col_letter(amount_col)}{row}", bill_data.bill_amount, True)
                logger.info(f"  Current month: {month} -> row {row}")

        if bill_data.monthly_history:
            for entry in bill_data.monthly_history:
                if not entry.month:
                    continue
                month = _normalize_month(entry.month)
                if month and month in MONTHS_ORDER:
                    row = base_row + DATA_START_ROW + MONTHS_ORDER.index(month)
                    if entry.units_consumed is not None:
                        write_cell(f"{_col_letter(units_col)}{row}", entry.units_consumed, True)
                    if entry.bill_amount is not None:
                        write_cell(f"{_col_letter(amount_col)}{row}", entry.bill_amount, True)

        if pending_updates:
            def do_batch():
                return ws.batch_update(pending_updates, value_input_option="USER_ENTERED")
            try:
                _run_with_retries(do_batch)
            except Exception as update_err:
                msg = str(update_err)
                if "exceeds grid limits" in msg.lower():
                    _ensure_sheet_size(ws, needed_rows=start_row + block_height - 1, needed_cols=end_col_idx)
                    _run_with_retries(do_batch)
                else:
                    raise

        logger.info(f"Google Sheet updated: {written} cells for consumer {consumer_num}")
        range_ref = f"{label_col}{start_row}"
        return {
            "success": True,
            "sheet_url": f"{SHEET_URL}#gid=0&range={range_ref}",
            "method": "gspread",
            "cells_updated": written,
            "section_column": _col_letter(start_col),
            "section_start_row": start_row,
            "slot": slot_idx,
        }

    except Exception as e:
        logger.error(f"Google Sheet update failed: {e}", exc_info=True)
        return {"success": False, "error": str(e), "sheet_url": SHEET_URL}
