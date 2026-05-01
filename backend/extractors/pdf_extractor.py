"""
PDF text extraction using pdfplumber.
Handles text-based PDF electricity bills.
"""

import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def extract_text_from_pdf(file_path: str) -> str:
    """
    Extract text content from a PDF file using pdfplumber.

    Args:
        file_path: Path to the PDF file

    Returns:
        Concatenated text from all pages

    Raises:
        ValueError: If the PDF contains no extractable text
    """
    try:
        import pdfplumber
    except ImportError:
        raise ImportError("pdfplumber is required for PDF extraction. Install: pip install pdfplumber")

    file_path = Path(file_path)
    if not file_path.exists():
        raise FileNotFoundError(f"PDF file not found: {file_path}")

    logger.info(f"Extracting text from PDF: {file_path.name}")
    all_text = []

    with pdfplumber.open(str(file_path)) as pdf:
        logger.info(f"PDF has {len(pdf.pages)} page(s)")

        for i, page in enumerate(pdf.pages):
            page_text = page.extract_text()
            if page_text:
                all_text.append(page_text)
                logger.debug(f"Page {i+1}: extracted {len(page_text)} characters")

            # Also try extracting tables for structured data
            tables = page.extract_tables()
            if tables:
                for table in tables:
                    table_text = "\n".join(
                        " | ".join(str(cell) if cell else "" for cell in row)
                        for row in table
                    )
                    all_text.append(f"\n[TABLE DATA]\n{table_text}\n[/TABLE DATA]")
                    logger.debug(f"Page {i+1}: extracted {len(tables)} table(s)")

    combined_text = "\n\n".join(all_text).strip()

    if not combined_text:
        raise ValueError(
            "No text could be extracted from the PDF. "
            "The file may be a scanned/image-based PDF. "
            "Try uploading as an image or use OCR processing."
        )

    logger.info(f"Total extracted text: {len(combined_text)} characters")
    return combined_text
