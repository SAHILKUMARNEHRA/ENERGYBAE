"""
Image-based bill extraction using Groq Vision API.
Sends bill images directly to Groq's multimodal model for analysis.

Key improvements:
- Removed MedianFilter (was blurring text on bills)
- Increased max resolution to 3072px for better text readability
- Added upscaling for small images
- Uses detailed VISION_DIRECT_EXTRACTION_PROMPT for accurate extraction
- Separate function for direct structured extraction (bypasses text→parse two-step)
"""

import base64
import logging
from pathlib import Path
from io import BytesIO

logger = logging.getLogger(__name__)


def preprocess_image(file_path: str) -> bytes:
    """
    Preprocess bill image for better extraction accuracy.
    Focuses on enhancing text readability WITHOUT blurring.

    Args:
        file_path: Path to the image file

    Returns:
        Processed image as bytes (JPEG format)
    """
    from PIL import Image, ImageEnhance

    img = Image.open(file_path)

    # Convert to RGB if needed (handles RGBA, palette, etc.)
    if img.mode != "RGB":
        img = img.convert("RGB")

    # Upscale small images for better text readability
    min_dimension = 1500
    if min(img.size) < min_dimension:
        scale = min_dimension / min(img.size)
        new_size = (int(img.size[0] * scale), int(img.size[1] * scale))
        img = img.resize(new_size, Image.LANCZOS)
        logger.info(f"Upscaled small image to {new_size}")

    # Resize if too large (Groq has input size limits)
    max_dimension = 3072
    if max(img.size) > max_dimension:
        ratio = max_dimension / max(img.size)
        new_size = (int(img.size[0] * ratio), int(img.size[1] * ratio))
        img = img.resize(new_size, Image.LANCZOS)
        logger.info(f"Resized large image to {new_size}")

    # Enhance contrast slightly for better text readability
    enhancer = ImageEnhance.Contrast(img)
    img = enhancer.enhance(1.2)

    # Enhance sharpness to make text crisper
    enhancer = ImageEnhance.Sharpness(img)
    img = enhancer.enhance(1.8)

    # Slight brightness boost for dark scans
    enhancer = ImageEnhance.Brightness(img)
    img = enhancer.enhance(1.05)

    # NOTE: No MedianFilter — it was blurring small text on bills
    # NOTE: No binarization — color information helps Vision models

    # Save to bytes with high quality
    buffer = BytesIO()
    img.save(buffer, format="JPEG", quality=95)
    return buffer.getvalue()


def image_to_base64(file_path: str) -> str:
    """
    Convert an image file to base64 string for Groq Vision API.

    Args:
        file_path: Path to the image file

    Returns:
        Base64-encoded string of the processed image
    """
    image_bytes = preprocess_image(file_path)
    return base64.b64encode(image_bytes).decode("utf-8")


def extract_text_from_image_vision(file_path: str, api_key: str, model: str) -> str:
    """
    Extract bill data from an image using Groq Vision API.
    Uses the detailed VISION_DIRECT_EXTRACTION_PROMPT for maximum accuracy.

    Args:
        file_path: Path to the bill image
        api_key: Groq API key
        model: Groq vision model name

    Returns:
        Raw text description of the bill content from the vision model
    """
    from langchain_groq import ChatGroq
    from langchain_core.messages import HumanMessage
    from ai_pipeline.prompts import VISION_DIRECT_EXTRACTION_PROMPT

    logger.info(f"Processing image with Groq Vision: {Path(file_path).name}")

    # Convert image to base64
    image_b64 = image_to_base64(file_path)

    # Determine MIME type
    ext = Path(file_path).suffix.lower()
    mime_map = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
    mime_type = mime_map.get(ext, "image/jpeg")

    # Create vision model with temperature=0 for deterministic output
    llm = ChatGroq(
        api_key=api_key,
        model=model,
        temperature=0,
        max_tokens=4096,
    )

    # Build multimodal message with detailed extraction prompt
    message = HumanMessage(
        content=[
            {
                "type": "text",
                "text": VISION_DIRECT_EXTRACTION_PROMPT,
            },
            {
                "type": "image_url",
                "image_url": {"url": f"data:{mime_type};base64,{image_b64}"},
            },
        ]
    )

    response = llm.invoke([message])
    extracted_text = response.content

    logger.info(f"Vision extraction completed: {len(extracted_text)} characters")
    logger.debug(f"Vision raw output (first 500 chars): {extracted_text[:500]}")
    return extracted_text
