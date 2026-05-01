"""
LangGraph-based extraction pipeline for electricity bill processing.

Workflow:
  load_document → extract_text → parse_with_llm → clean_data → validate_data → fill_excel → generate_output
  
Uses Groq API (Llama 3.3 70B) for structured data extraction via LangChain.
Includes a dedicated data cleaning step to fix common extraction errors.
"""

import re
import logging
import os
import uuid
from typing import TypedDict, Optional
from pathlib import Path
from datetime import datetime

from langgraph.graph import StateGraph, END
from langchain_groq import ChatGroq
from langchain_core.messages import HumanMessage, SystemMessage

from ai_pipeline.schemas import BillData, ExtractionResult, MonthlyConsumption
from ai_pipeline.prompts import TEXT_EXTRACTION_PROMPT, VISION_EXTRACTION_PROMPT, COMPACT_EXTRACTION_PROMPT
from extractors.pdf_extractor import extract_text_from_pdf
from extractors.image_extractor import extract_text_from_image_vision
from extractors.ocr_processor import is_tesseract_available, extract_text_with_ocr
from excel_handler.template_filler import fill_excel_template
from config import settings

logger = logging.getLogger(__name__)


# ---------------------
# State Definition
# ---------------------

class PipelineState(TypedDict):
    """State passed through the LangGraph pipeline."""
    file_path: str
    file_type: str                    # "pdf" or "image"
    raw_text: Optional[str]           # Extracted raw text
    extracted_data: Optional[dict]    # Parsed bill data as dict
    is_valid: bool                    # Validation result
    retry_count: int                  # Number of parse retries
    max_retries: int                  # Max retries allowed
    excel_path: Optional[str]        # Path to generated Excel file
    error: Optional[str]             # Error message if any
    extraction_method: str           # "pdf", "vision", "ocr"


# ---------------------
# Data Cleaning Utilities
# ---------------------

# Month name mappings for normalization
MONTH_NAMES = {
    "jan": "January", "feb": "February", "mar": "March", "apr": "April",
    "may": "May", "jun": "June", "jul": "July", "aug": "August",
    "sep": "September", "oct": "October", "nov": "November", "dec": "December",
    "january": "January", "february": "February", "march": "March",
    "april": "April", "june": "June", "july": "July", "august": "August",
    "september": "September", "october": "October", "november": "November",
    "december": "December",
}

MONTH_NUM_TO_NAME = {
    "01": "January", "02": "February", "03": "March", "04": "April",
    "05": "May", "06": "June", "07": "July", "08": "August",
    "09": "September", "10": "October", "11": "November", "12": "December",
    "1": "January", "2": "February", "3": "March", "4": "April",
    "5": "May", "6": "June", "7": "July", "8": "August",
    "9": "September",
}


def clean_billing_month(raw_month: str) -> Optional[str]:
    """
    Normalize billing month to 'MonthName YYYY' format.
    Handles many common formats and OCR errors.
    """
    if not raw_month:
        return None

    raw = raw_month.strip()
    logger.debug(f"Cleaning billing month: '{raw}'")

    # Already correct format: "January 2026"
    match = re.match(r'^([A-Za-z]+)\s+(\d{4})$', raw)
    if match:
        month_str = match.group(1).lower()
        year = match.group(2)
        if month_str in MONTH_NAMES:
            return f"{MONTH_NAMES[month_str]} {year}"

    # Format: "01/2026" or "01-2026" or "01.2026"
    match = re.match(r'^(\d{1,2})[/\-.](\d{4})$', raw)
    if match:
        month_num = match.group(1)
        year = match.group(2)
        if month_num in MONTH_NUM_TO_NAME:
            return f"{MONTH_NUM_TO_NAME[month_num]} {year}"

    # Format: "2026-01" or "2026/01"
    match = re.match(r'^(\d{4})[/\-.](\d{1,2})$', raw)
    if match:
        year = match.group(1)
        month_num = match.group(2)
        if month_num in MONTH_NUM_TO_NAME:
            return f"{MONTH_NUM_TO_NAME[month_num]} {year}"

    # Format: "Jan-2026" or "FEB-2025"
    match = re.match(r'^([A-Za-z]+)[/\-.](\d{4})$', raw)
    if match:
        month_str = match.group(1).lower()[:3]
        year = match.group(2)
        if month_str in MONTH_NAMES:
            return f"{MONTH_NAMES[month_str]} {year}"

    # Format with OCR errors: "10-0F-2026" → likely "10/2025" or date "10/0F/2026"
    # Try to extract any 4-digit year and any month indicator
    match = re.match(r'^(\d{1,2})[/\-.](?:\d{1,2}|[A-Za-z]{1,2})[/\-.](\d{4})$', raw)
    if match:
        day_or_month = match.group(1)
        year = match.group(2)
        # If first number <= 12, treat as month
        if int(day_or_month) <= 12:
            return f"{MONTH_NUM_TO_NAME.get(day_or_month, 'January')} {year}"

    # Full date format: "15-01-2026" or "15/01/2026" → extract month
    match = re.match(r'^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})$', raw)
    if match:
        d1, d2, year = match.group(1), match.group(2), match.group(3)
        # DD/MM/YYYY format (Indian standard)
        if int(d2) <= 12:
            return f"{MONTH_NUM_TO_NAME.get(d2, 'January')} {year}"
        elif int(d1) <= 12:
            return f"{MONTH_NUM_TO_NAME.get(d1, 'January')} {year}"

    # Last resort: try Python's dateutil
    try:
        for fmt in ["%B %Y", "%b %Y", "%m/%Y", "%Y-%m", "%d-%m-%Y", "%d/%m/%Y",
                     "%m-%Y", "%Y/%m", "%B-%Y", "%b-%Y"]:
            try:
                dt = datetime.strptime(raw, fmt)
                return dt.strftime("%B %Y")
            except ValueError:
                continue
    except Exception:
        pass

    logger.warning(f"Could not normalize billing month: '{raw}'")
    return raw  # Return as-is rather than None


def clean_due_date(raw_date: str) -> Optional[str]:
    """Normalize due date to DD/MM/YYYY format."""
    if not raw_date:
        return None

    raw = raw_date.strip()

    # Already correct: "28/01/2026"
    match = re.match(r'^(\d{1,2})/(\d{1,2})/(\d{4})$', raw)
    if match:
        return f"{int(match.group(1)):02d}/{int(match.group(2)):02d}/{match.group(3)}"

    # Format: "28-01-2026"
    match = re.match(r'^(\d{1,2})-(\d{1,2})-(\d{4})$', raw)
    if match:
        return f"{int(match.group(1)):02d}/{int(match.group(2)):02d}/{match.group(3)}"

    # OCR garbled dates like "98-01-2026" → likely "28-01-2026"
    match = re.match(r'^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})$', raw)
    if match:
        day = int(match.group(1))
        month = int(match.group(2))
        year = match.group(3)
        # Fix impossible days (OCR errors)
        if day > 31:
            # Try common OCR misreads: 9→2 (98→28), 6→0 (60→00)
            day_str = str(day)
            fixes = {"9": "2", "6": "0", "0": "0"}
            fixed = fixes.get(day_str[0], day_str[0]) + day_str[1]
            try:
                day = int(fixed)
            except ValueError:
                day = 28  # Safe default
        if day > 31:
            day = 28
        if month > 12:
            month = 1
        return f"{day:02d}/{month:02d}/{year}"

    # Try parsing with dateutil
    for fmt in ["%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%d %B %Y", "%d %b %Y"]:
        try:
            dt = datetime.strptime(raw, fmt)
            return dt.strftime("%d/%m/%Y")
        except ValueError:
            continue

    logger.warning(f"Could not normalize due date: '{raw}'")
    return raw


def clean_consumer_number(raw_number: str) -> Optional[str]:
    """Clean consumer number — digits only."""
    if not raw_number:
        return None
    # Remove all non-digit characters
    cleaned = re.sub(r'[^0-9]', '', str(raw_number))
    if len(cleaned) >= 10:  # MSEDCL numbers are typically 13 digits
        return cleaned
    return str(raw_number).strip()


def clean_numeric(value, field_name: str = "") -> Optional[float]:
    """Clean a numeric value — remove currency symbols, commas, etc."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    # String cleaning
    s = str(value).strip()
    s = re.sub(r'[₹,\s]', '', s)  # Remove ₹, commas, spaces
    s = re.sub(r'[A-Za-z]', '', s)  # Remove any letters
    s = s.strip('.-')
    try:
        return float(s)
    except (ValueError, TypeError):
        logger.warning(f"Could not parse numeric value for {field_name}: '{value}'")
        return None


# ---------------------
# Pipeline Nodes
# ---------------------

def load_document(state: PipelineState) -> PipelineState:
    """Determine file type and prepare for extraction."""
    file_path = state["file_path"]
    ext = Path(file_path).suffix.lower()

    if ext == ".pdf":
        file_type = "pdf"
    elif ext in (".jpg", ".jpeg", ".png"):
        file_type = "image"
    else:
        return {**state, "error": f"Unsupported file type: {ext}", "is_valid": False}

    logger.info(f"Document loaded: {Path(file_path).name} (type: {file_type})")
    return {**state, "file_type": file_type, "retry_count": 0, "max_retries": 3}


def extract_text(state: PipelineState) -> PipelineState:
    """Extract text from the document using appropriate method."""
    if state.get("error"):
        return state

    file_path = state["file_path"]
    file_type = state["file_type"]

    try:
        if file_type == "pdf":
            try:
                raw_text = extract_text_from_pdf(file_path)
                return {**state, "raw_text": raw_text, "extraction_method": "pdf"}
            except ValueError:
                logger.info("PDF appears to be scanned/image-based, trying OCR...")
                if is_tesseract_available():
                    raw_text = extract_text_with_ocr(file_path)
                    return {**state, "raw_text": raw_text, "extraction_method": "ocr"}
                else:
                    return {**state, "error": "PDF is image-based but Tesseract OCR is not installed"}

        elif file_type == "image":
            if settings.GROQ_API_KEY:
                try:
                    raw_text = extract_text_from_image_vision(
                        file_path,
                        api_key=settings.GROQ_API_KEY,
                        model=settings.GROQ_VISION_MODEL,
                    )
                    return {**state, "raw_text": raw_text, "extraction_method": "vision"}
                except Exception as e:
                    logger.warning(f"Groq Vision failed: {e}, falling back to OCR")

            if is_tesseract_available():
                raw_text = extract_text_with_ocr(file_path)
                return {**state, "raw_text": raw_text, "extraction_method": "ocr"}
            else:
                return {**state, "error": "No extraction method available. Set GROQ_API_KEY or install Tesseract."}

    except Exception as e:
        logger.error(f"Extraction failed: {e}")
        return {**state, "error": f"Text extraction failed: {str(e)}"}

    return {**state, "error": "Unknown extraction error"}


def parse_with_llm(state: PipelineState) -> PipelineState:
    """Use Groq LLM to parse extracted text into structured data.
    Tries primary model first, falls back to lighter model on rate limits.
    Fallback model uses manual JSON parsing (not structured output) for tolerance."""
    if state.get("error"):
        return state

    raw_text = state.get("raw_text", "")
    if not raw_text:
        return {**state, "error": "No text available for parsing"}

    import json as json_module

    # Models to try: primary first, then fallback
    models_to_try = [settings.GROQ_MODEL, settings.GROQ_FALLBACK_MODEL]
    last_error = None

    for model_name in models_to_try:
        try:
            logger.info(f"Attempting LLM parse with model: {model_name}")
            is_fallback = (model_name == settings.GROQ_FALLBACK_MODEL)

            llm = ChatGroq(
                api_key=settings.GROQ_API_KEY,
                model=model_name,
                temperature=0,
                max_tokens=2048,
            )

            if is_fallback:
                # Fallback: use plain text + manual JSON parsing (more tolerant)
                truncated_text = raw_text[:3000] if len(raw_text) > 3000 else raw_text
                json_prompt = COMPACT_EXTRACTION_PROMPT.format(bill_text=truncated_text)
                json_prompt += "\n\nRespond with ONLY a valid JSON object containing the fields above. No explanation."
                response = llm.invoke(json_prompt)
                response_text = response.content.strip()

                # Extract JSON from response
                json_str = response_text
                if "```" in json_str:
                    # Extract from code block
                    start = json_str.find("{")
                    end = json_str.rfind("}") + 1
                    if start >= 0 and end > start:
                        json_str = json_str[start:end]
                elif not json_str.startswith("{"):
                    start = json_str.find("{")
                    end = json_str.rfind("}") + 1
                    if start >= 0 and end > start:
                        json_str = json_str[start:end]

                parsed = json_module.loads(json_str)
                # Coerce string numbers to proper types
                for key in ["sanctioned_load_kw", "bill_amount", "fixed_charges", "confidence_score"]:
                    if key in parsed and isinstance(parsed[key], str):
                        try:
                            parsed[key] = float(parsed[key])
                        except (ValueError, TypeError):
                            parsed[key] = None
                for key in ["units_consumed", "solar_panel_capacity_w"]:
                    if key in parsed and isinstance(parsed[key], str):
                        try:
                            parsed[key] = int(float(parsed[key]))
                        except (ValueError, TypeError):
                            parsed[key] = None

                extracted = parsed
                logger.info(f"LLM parsed ({model_name} fallback): consumer={extracted.get('consumer_name')}, "
                           f"units={extracted.get('units_consumed')}, amount={extracted.get('bill_amount')}")
                return {**state, "extracted_data": extracted}

            else:
                # Primary: use structured output (tool calling)
                structured_llm = llm.with_structured_output(BillData)
                prompt = TEXT_EXTRACTION_PROMPT.format(bill_text=raw_text)
                result = structured_llm.invoke(prompt)

                if result:
                    extracted = result.model_dump()
                    logger.info(f"LLM parsed ({model_name}): consumer={extracted.get('consumer_name')}, "
                               f"units={extracted.get('units_consumed')}, amount={extracted.get('bill_amount')}")
                    return {**state, "extracted_data": extracted}
                else:
                    last_error = "LLM returned empty result"
                    continue

        except Exception as e:
            error_str = str(e)
            last_error = e
            # If rate limited (429) or too large (413) or tool validation (400), try fallback
            if "429" in error_str or "413" in error_str or "rate_limit" in error_str.lower() or "tool_use_failed" in error_str:
                logger.warning(f"Error on {model_name} ({error_str[:80]}...), trying next model...")
                continue
            else:
                logger.error(f"LLM parsing failed (attempt {state.get('retry_count', 0) + 1}): {e}")
                break

    # All models failed
    retry_count = state.get("retry_count", 0) + 1
    max_retries = state.get("max_retries", 3)
    if retry_count >= max_retries:
        return {
            **state,
            "retry_count": retry_count,
            "error": f"LLM parsing failed after {retry_count} attempts: {str(last_error)}",
            "is_valid": False,
        }
    return {
        **state,
        "retry_count": retry_count,
        "is_valid": False,
    }


def clean_data(state: PipelineState) -> PipelineState:
    """
    Clean and normalize extracted data to fix common extraction errors.
    This step runs AFTER LLM parsing and BEFORE validation.
    
    Fixes: garbled dates, wrong number formats, OCR artifacts, etc.
    """
    if state.get("error"):
        return state

    data = state.get("extracted_data")
    if not data:
        return state

    logger.info("Running data cleaning and normalization...")

    # --- Clean billing_month ---
    if data.get("billing_month"):
        original = data["billing_month"]
        cleaned = clean_billing_month(data["billing_month"])
        if cleaned and cleaned != original:
            logger.info(f"Fixed billing_month: '{original}' → '{cleaned}'")
        data["billing_month"] = cleaned

    # --- Clean due_date ---
    if data.get("due_date"):
        original = data["due_date"]
        cleaned = clean_due_date(data["due_date"])
        if cleaned and cleaned != original:
            logger.info(f"Fixed due_date: '{original}' → '{cleaned}'")
        data["due_date"] = cleaned

    # --- Clean consumer_number ---
    if data.get("consumer_number"):
        original = data["consumer_number"]
        cleaned = clean_consumer_number(data["consumer_number"])
        if cleaned and cleaned != original:
            logger.info(f"Fixed consumer_number: '{original}' → '{cleaned}'")
        data["consumer_number"] = cleaned

    # --- Clean consumer_name ---
    if data.get("consumer_name"):
        # Remove extra whitespace, normalize casing artifacts
        name = data["consumer_name"].strip()
        name = re.sub(r'\s+', ' ', name)  # Collapse multiple spaces
        data["consumer_name"] = name

    # --- Clean numeric fields ---
    if data.get("bill_amount") is not None:
        cleaned = clean_numeric(data["bill_amount"], "bill_amount")
        if cleaned is not None and cleaned > 0:
            data["bill_amount"] = cleaned
        elif cleaned == 0:
            data["bill_amount"] = None  # 0 amount is likely an error

    if data.get("fixed_charges") is not None:
        data["fixed_charges"] = clean_numeric(data["fixed_charges"], "fixed_charges")

    if data.get("sanctioned_load_kw") is not None:
        cleaned = clean_numeric(data["sanctioned_load_kw"], "sanctioned_load_kw")
        if cleaned is not None and 0 < cleaned <= 500:
            data["sanctioned_load_kw"] = cleaned
        else:
            logger.warning(f"Suspicious sanctioned_load_kw: {cleaned}")

    # --- Clean units_consumed ---
    if data.get("units_consumed") is not None:
        try:
            units = int(float(str(data["units_consumed"])))
            if 0 <= units <= 100000:  # Reasonable range
                data["units_consumed"] = units
            else:
                logger.warning(f"Suspicious units_consumed: {units}")
                data["units_consumed"] = None
        except (ValueError, TypeError):
            data["units_consumed"] = None

    # --- Clean monthly_history ---
    if data.get("monthly_history"):
        cleaned_history = []
        for entry in data["monthly_history"]:
            if isinstance(entry, dict):
                month = entry.get("month")
                if month:
                    entry["month"] = clean_billing_month(month) or month
                # Clean units
                if entry.get("units_consumed") is not None:
                    try:
                        entry["units_consumed"] = int(float(str(entry["units_consumed"])))
                    except (ValueError, TypeError):
                        entry["units_consumed"] = None
                # Clean amount
                if entry.get("bill_amount") is not None:
                    entry["bill_amount"] = clean_numeric(entry["bill_amount"], "history_bill_amount")
                cleaned_history.append(entry)
        data["monthly_history"] = cleaned_history if cleaned_history else None

    logger.info(f"Data cleaning complete. Key values: "
                f"name='{data.get('consumer_name')}', "
                f"month='{data.get('billing_month')}', "
                f"units={data.get('units_consumed')}, "
                f"amount={data.get('bill_amount')}, "
                f"due={data.get('due_date')}")

    return {**state, "extracted_data": data}


def validate_data(state: PipelineState) -> PipelineState:
    """Validate extracted data for completeness and correctness."""
    if state.get("error"):
        return state

    data = state.get("extracted_data")
    if not data:
        # No data — LLM parse likely failed with an exception
        retry_count = state.get("retry_count", 0)
        max_retries = state.get("max_retries", 3)
        if retry_count < max_retries:
            logger.warning(f"No extracted data available (attempt {retry_count + 1}/{max_retries}). Will retry parsing.")
            return {**state, "is_valid": False, "retry_count": retry_count + 1}
        else:
            logger.error("No extracted data after all retries.")
            return {**state, "is_valid": False, "error": "Failed to extract any data from the bill after multiple attempts"}

    issues = []

    # Required fields
    if not data.get("consumer_name"):
        issues.append("Missing consumer name")
    if not data.get("consumer_number"):
        issues.append("Missing consumer number")
    if not data.get("sanctioned_load_kw") or (isinstance(data.get("sanctioned_load_kw"), (int, float)) and data["sanctioned_load_kw"] <= 0):
        issues.append("Missing or invalid sanctioned load")
    if not data.get("billing_month"):
        issues.append("Missing billing month")
    if data.get("units_consumed") is None:
        issues.append("Missing units consumed")

    if issues:
        retry_count = state.get("retry_count", 0)
        max_retries = state.get("max_retries", 3)
        if retry_count < max_retries - 1:
            logger.warning(f"Validation issues (attempt {retry_count + 1}/{max_retries}): {issues}")
            return {**state, "is_valid": False, "extracted_data": data, "retry_count": retry_count + 1}
        else:
            # Max retries exhausted — accept with defaults
            logger.warning(f"Max retries reached. Accepting with defaults. Issues: {issues}")
            data["confidence_score"] = max(0.3, (data.get("confidence_score") or 0.5) - 0.2)
            if data.get("units_consumed") is None:
                data["units_consumed"] = 0
            if not data.get("consumer_name"):
                data["consumer_name"] = "Unknown Consumer"
            if not data.get("consumer_number"):
                data["consumer_number"] = "000000000000"
            if not data.get("sanctioned_load_kw"):
                data["sanctioned_load_kw"] = 1.0
            if not data.get("connection_type"):
                data["connection_type"] = "Unknown"
            if not data.get("billing_month"):
                data["billing_month"] = "January 2026"

    # Mark as valid
    state_update = {**state, "extracted_data": data, "is_valid": True}
    logger.info("Data validation passed (is_valid=True)")
    return state_update


def fill_excel(state: PipelineState) -> PipelineState:
    """Populate the Excel template with extracted data."""
    if state.get("error"):
        return state

    data = state.get("extracted_data")
    if not data:
        return {**state, "error": "No data available for Excel population"}

    try:
        output_name = f"solar_analysis_{uuid.uuid4().hex[:8]}.xlsx"
        output_path = os.path.join(settings.OUTPUT_DIR, output_name)

        bill_data = BillData(**data)
        fill_excel_template(
            template_path=settings.TEMPLATE_PATH,
            output_path=output_path,
            bill_data=bill_data,
        )

        logger.info(f"Excel file generated: {output_name}")
        return {**state, "excel_path": output_path}

    except Exception as e:
        logger.error(f"Excel filling failed: {e}")
        return {**state, "error": f"Excel generation failed: {str(e)}"}


def generate_output(state: PipelineState) -> PipelineState:
    """Final node — prepare the output response."""
    logger.info("Pipeline completed successfully")
    return state


# ---------------------
# Routing Logic
# ---------------------

def should_retry_parse(state: PipelineState) -> str:
    """Decide whether to retry parsing or proceed."""
    if state.get("error"):
        return "generate_output"
    if state.get("is_valid"):
        return "fill_excel"
    if state.get("retry_count", 0) < state.get("max_retries", 3):
        return "parse_with_llm"
    return "generate_output"


# ---------------------
# Build Pipeline
# ---------------------

def build_pipeline() -> StateGraph:
    """Construct and compile the LangGraph extraction pipeline."""
    workflow = StateGraph(PipelineState)

    # Add nodes (including new clean_data step)
    workflow.add_node("load_document", load_document)
    workflow.add_node("extract_text", extract_text)
    workflow.add_node("parse_with_llm", parse_with_llm)
    workflow.add_node("clean_data", clean_data)
    workflow.add_node("validate_data", validate_data)
    workflow.add_node("fill_excel", fill_excel)
    workflow.add_node("generate_output", generate_output)

    # Define edges
    workflow.set_entry_point("load_document")
    workflow.add_edge("load_document", "extract_text")
    workflow.add_edge("extract_text", "parse_with_llm")
    workflow.add_edge("parse_with_llm", "clean_data")      # NEW: clean after parse
    workflow.add_edge("clean_data", "validate_data")        # then validate

    # Conditional: retry parse or proceed to Excel
    workflow.add_conditional_edges(
        "validate_data",
        should_retry_parse,
        {
            "parse_with_llm": "parse_with_llm",
            "fill_excel": "fill_excel",
            "generate_output": "generate_output",
        },
    )
    workflow.add_edge("fill_excel", "generate_output")
    workflow.add_edge("generate_output", END)

    return workflow.compile()


# Lazy-compiled pipeline instance
_pipeline = None


def get_pipeline():
    """Get or build the pipeline (lazy initialization)."""
    global _pipeline
    if _pipeline is None:
        _pipeline = build_pipeline()
    return _pipeline


async def process_bill(file_path: str) -> ExtractionResult:
    """
    Process an electricity bill through the full pipeline.

    Args:
        file_path: Path to the uploaded bill file (PDF or image)

    Returns:
        ExtractionResult with extracted data and Excel path
    """
    initial_state: PipelineState = {
        "file_path": file_path,
        "file_type": "",
        "raw_text": None,
        "extracted_data": None,
        "is_valid": False,
        "retry_count": 0,
        "max_retries": 3,
        "excel_path": None,
        "error": None,
        "extraction_method": "unknown",
    }

    try:
        # Reset pipeline to pick up any code changes
        global _pipeline
        _pipeline = None

        final_state = get_pipeline().invoke(initial_state)

        if final_state.get("error"):
            return ExtractionResult(
                success=False,
                error=final_state["error"],
                raw_text=final_state.get("raw_text"),
                extraction_method=final_state.get("extraction_method", "unknown"),
            )

        bill_data = BillData(**final_state["extracted_data"]) if final_state.get("extracted_data") else None

        return ExtractionResult(
            success=True,
            data=bill_data,
            raw_text=final_state.get("raw_text"),
            extraction_method=final_state.get("extraction_method", "unknown"),
        )

    except Exception as e:
        logger.error(f"Pipeline execution failed: {e}")
        return ExtractionResult(
            success=False,
            error=f"Pipeline error: {str(e)}",
        )
