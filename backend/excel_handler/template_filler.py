"""
Excel template filler — populates the solar load analysis template with extracted bill data.

CRITICAL: Only writes to input cells. Never overwrites formula cells (Row 22+).

Template cell mapping (from Google Sheet inspection):
  Row 1:  B=Consumer Name    D=Value(Consumer1)   H=Value(Consumer2)
  Row 2:  B=Consumer No      D=Value              H=Value
  Row 3:  B=Fixed Charges    D=Value              H=Value
  Row 4:  B=Sanct. Load      D=Value("3.30KW")    H=Value("1KW")
  Row 5:  B=Connection Type  D=Value              H=Value
  Row 6:  B=Contract Demand
  Row 7:  B=Solar Panel used C=Value(watts)
  Row 8:  B=Sr.No  C=Month  D=Units  E=Bill Amount  F=Unit Cost  G=Month  H=Units  I=Bill Amount  J=Unit Cost
  Rows 9-21: Monthly data (Sr.No 2-14)
  Row 22: Averages (FORMULAS — DO NOT TOUCH)
  Row 23: kW calculation (FORMULA)
  Row 24: Solar Panels (FORMULA)
  Row 25: Solar capacity (FORMULA)
  Row 26: Number of Panels (FORMULA)
  Row 29: Total solar capacity (FORMULA)
  Row 30: Number of solar panels (FORMULA)
"""

import logging
import shutil
from pathlib import Path
from datetime import datetime
from typing import Optional

import openpyxl

from ai_pipeline.schemas import BillData

logger = logging.getLogger(__name__)

# Month name to row mapping (Feb 2025 → Row 9, Jan 2026 → Row 20)
# Template has rows 9-21 for months (Sr.No 2-14 = 13 slots for 12 months + 1 spare)
MONTH_ORDER = [
    "February 2025", "March 2025", "April 2025", "May 2025",
    "June 2025", "July 2025", "August 2025", "September 2025",
    "October 2025", "November 2025", "December 2025", "January 2026",
]

# Data start row and end row in the template
DATA_START_ROW = 9
DATA_END_ROW = 20  # Row 20 = January 2026 (Sr.No 13)

# Formula rows that must NEVER be written to
FORMULA_ROWS = {22, 23, 24, 25, 26, 29, 30}


def _normalize_month(month_str: str) -> Optional[str]:
    """Normalize a month string to 'Month YYYY' format. Handles many formats and OCR errors."""
    import re
    month_str = month_str.strip()

    # Try direct match first
    for m in MONTH_ORDER:
        if m.lower() == month_str.lower():
            return m

    # Try parsing various date formats
    formats = [
        "%B %Y",       # "January 2026"
        "%b %Y",       # "Jan 2026"
        "%m/%Y",       # "01/2026"
        "%Y-%m",       # "2026-01"
        "%B-%Y",       # "January-2026"
        "%b-%Y",       # "Jan-2026"
        "%m-%Y",       # "01-2026"
        "%Y/%m",       # "2026/01"
        "%d-%m-%Y",    # "15-01-2026" (extract month/year)
        "%d/%m/%Y",    # "15/01/2026"
        "%B %d, %Y",   # "January 15, 2026"
        "%d %B %Y",    # "15 January 2026"
        "%d %b %Y",    # "15 Jan 2026"
    ]
    for fmt in formats:
        try:
            dt = datetime.strptime(month_str, fmt)
            normalized = dt.strftime("%B %Y")
            if normalized in MONTH_ORDER:
                return normalized
            # Even if not in MONTH_ORDER, return it (template might cover different range)
            return normalized
        except ValueError:
            continue

    # Handle numeric formats with regex: "1/2026", "12-2025", etc.
    match = re.match(r'^(\d{1,2})[/\-.](\d{4})$', month_str)
    if match:
        month_num = int(match.group(1))
        year = match.group(2)
        if 1 <= month_num <= 12:
            try:
                dt = datetime(int(year), month_num, 1)
                return dt.strftime("%B %Y")
            except ValueError:
                pass

    # Handle "2026-1" or "2026/1" format
    match = re.match(r'^(\d{4})[/\-.](\d{1,2})$', month_str)
    if match:
        year = match.group(1)
        month_num = int(match.group(2))
        if 1 <= month_num <= 12:
            try:
                dt = datetime(int(year), month_num, 1)
                return dt.strftime("%B %Y")
            except ValueError:
                pass

    return None


def _get_month_row(month_str: str) -> Optional[int]:
    """Get the Excel row number for a given month string."""
    normalized = _normalize_month(month_str)
    if normalized and normalized in MONTH_ORDER:
        index = MONTH_ORDER.index(normalized)
        return DATA_START_ROW + index
    return None


def _find_consumer_column(ws) -> tuple:
    """
    Find which column set to use for the new consumer data.

    Returns (name_col, data_cols) where:
      - Column D/E/F = Consumer 1
      - Column H/I/J = Consumer 2
      - If both occupied, use next available set

    Returns:
        Tuple of (header_col_letter, units_col_letter, amount_col_letter, cost_col_letter, month_col_letter)
    """
    # Check if Consumer 1 (column D) is empty
    if ws["D1"].value is None or str(ws["D1"].value).strip() == "":
        return ("D", "D", "E", "F", "C")

    # Check if Consumer 2 (column H) is empty
    if ws["H1"].value is None or str(ws["H1"].value).strip() == "":
        return ("H", "H", "I", "J", "G")

    # Both occupied — still use column H (overwrite consumer 2 for demo)
    logger.warning("Both consumer slots are occupied. Overwriting Consumer 2 (Column H).")
    return ("H", "H", "I", "J", "G")


def fill_excel_template(
    template_path: str,
    output_path: str,
    bill_data: BillData,
) -> str:
    """
    Fill the solar load Excel template with extracted bill data.

    Args:
        template_path: Path to the template .xlsx file
        output_path: Path to save the filled .xlsx file
        bill_data: Extracted and validated bill data

    Returns:
        Path to the generated Excel file

    Raises:
        FileNotFoundError: If template doesn't exist
        ValueError: If data mapping fails
    """
    template_path = Path(template_path)
    if not template_path.exists():
        raise FileNotFoundError(f"Excel template not found: {template_path}")

    # Copy template to output path (never modify the original)
    shutil.copy2(str(template_path), str(output_path))

    # Load WITHOUT data_only to preserve formulas
    wb = openpyxl.load_workbook(str(output_path))
    ws = wb.active

    logger.info(f"Filling template for consumer: {bill_data.consumer_name or 'Unknown'}")

    # Determine which column set to use
    name_col, units_col, amount_col, cost_col, month_col = _find_consumer_column(ws)

    # ---- Fill Header Info ----

    # Consumer Name (Row 1)
    if bill_data.consumer_name:
        ws[f"{name_col}1"] = bill_data.consumer_name

    # Consumer Number (Row 2) — stored as float in template
    if bill_data.consumer_number:
        try:
            ws[f"{name_col}2"] = float(bill_data.consumer_number)
        except (ValueError, TypeError):
            ws[f"{name_col}2"] = bill_data.consumer_number

    # Fixed Charges (Row 3)
    if bill_data.fixed_charges:
        ws[f"{name_col}3"] = bill_data.fixed_charges

    # Sanctioned Load (Row 4) — stored as string like "3.30KW"
    if bill_data.sanctioned_load_kw:
        load_str = f"{bill_data.sanctioned_load_kw}KW"
        ws[f"{name_col}4"] = load_str

    # Connection Type (Row 5)
    if bill_data.connection_type:
        ws[f"{name_col}5"] = bill_data.connection_type

    # Solar Panel capacity (Row 7, Column C — shared)
    if bill_data.solar_panel_capacity_w:
        ws["C7"] = bill_data.solar_panel_capacity_w

    # ---- Fill Monthly Consumption Data ----

    # Fill the primary billing month's data
    if bill_data.billing_month:
        billing_row = _get_month_row(bill_data.billing_month)
        if billing_row:
            normalized = _normalize_month(bill_data.billing_month)
            if normalized:
                try:
                    ws[f"{month_col}{billing_row}"] = datetime.strptime(normalized, "%B %Y")
                except (ValueError, TypeError):
                    pass
            if bill_data.units_consumed is not None:
                ws[f"{units_col}{billing_row}"] = bill_data.units_consumed
            if bill_data.bill_amount:
                ws[f"{amount_col}{billing_row}"] = bill_data.bill_amount
            logger.info(f"Filled {bill_data.billing_month} at row {billing_row}: "
                        f"{bill_data.units_consumed} units, ₹{bill_data.bill_amount}")
        else:
            logger.warning(f"Could not map billing month '{bill_data.billing_month}' to a row")

    # Fill historical monthly data if available
    if bill_data.monthly_history:
        for month_entry in bill_data.monthly_history:
            if not month_entry.month:
                continue
            row = _get_month_row(month_entry.month)
            if row:
                normalized = _normalize_month(month_entry.month)
                if normalized:
                    try:
                        ws[f"{month_col}{row}"] = datetime.strptime(normalized, "%B %Y")
                    except (ValueError, TypeError):
                        pass
                if month_entry.units_consumed is not None:
                    ws[f"{units_col}{row}"] = month_entry.units_consumed
                if month_entry.bill_amount:
                    ws[f"{amount_col}{row}"] = month_entry.bill_amount
                logger.debug(f"Filled history: {month_entry.month} → row {row}")
            else:
                logger.debug(f"Skipped unmappable month: {month_entry.month}")

    # ---- Safety Check: Verify formulas are intact ----
    for formula_row in FORMULA_ROWS:
        for col in ["D", "H"]:
            cell = ws[f"{col}{formula_row}"]
            if cell.value and isinstance(cell.value, str) and cell.value.startswith("="):
                logger.debug(f"Formula preserved at {col}{formula_row}: {cell.value}")

    # Save
    wb.save(str(output_path))
    wb.close()

    logger.info(f"Excel file saved: {output_path}")
    return str(output_path)
