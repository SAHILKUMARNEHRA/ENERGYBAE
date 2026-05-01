"""
Tesseract OCR fallback processor for scanned/image-based bills.
Used when Groq Vision API is unavailable or as a supplementary extraction.
"""

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

# Track if tesseract is available
_tesseract_available = None


def is_tesseract_available() -> bool:
    """Check if Tesseract OCR is installed on the system."""
    global _tesseract_available
    if _tesseract_available is not None:
        return _tesseract_available

    try:
        import pytesseract
        pytesseract.get_tesseract_version()
        _tesseract_available = True
        logger.info("Tesseract OCR is available")
    except Exception:
        _tesseract_available = False
        logger.warning("Tesseract OCR is NOT available. Install: brew install tesseract")

    return _tesseract_available


def extract_text_with_ocr(file_path: str) -> str:
    """
    Extract text from an image using Tesseract OCR.

    Applies preprocessing (grayscale, threshold, denoise) for better accuracy.

    Args:
        file_path: Path to the image file

    Returns:
        Extracted text from the image

    Raises:
        RuntimeError: If Tesseract is not installed
    """
    if not is_tesseract_available():
        raise RuntimeError(
            "Tesseract OCR is not installed. "
            "Install via: brew install tesseract (macOS) or apt install tesseract-ocr (Linux)"
        )

    import pytesseract
    from PIL import Image, ImageFilter, ImageOps

    logger.info(f"Running Tesseract OCR on: {Path(file_path).name}")

    # Open and preprocess
    img = Image.open(file_path)

    # Convert to grayscale
    img = ImageOps.grayscale(img)

    # Increase contrast via autocontrast
    img = ImageOps.autocontrast(img, cutoff=2)

    # Apply slight sharpening
    img = img.filter(ImageFilter.SHARPEN)

    # Binarize with threshold for cleaner text
    threshold = 150
    img = img.point(lambda x: 255 if x > threshold else 0, "1")

    # Run OCR with English + custom config for bill format
    custom_config = r"--oem 3 --psm 6 -l eng"
    text = pytesseract.image_to_string(img, config=custom_config)

    if not text.strip():
        logger.warning("Tesseract extracted no text from the image")
        raise ValueError("OCR could not extract any text from the image")

    logger.info(f"Tesseract extracted {len(text)} characters")
    return text.strip()
