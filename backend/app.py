"""
Energybae Solar Load Calculator — FastAPI Backend

Endpoints:
  POST /api/upload       Upload a bill (PDF/image) → extract data → return filled Excel
  GET  /api/download/{f} Download a generated Excel file
  GET  /api/health       Health check
  GET  /                 Serve frontend
"""

import os
import uuid
import logging
import asyncio
from pathlib import Path

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

from config import settings
from ai_pipeline.schemas import UploadResponse
from ai_pipeline.langgraph_agent import process_bill
from excel_handler.sheets_integration import update_google_sheet, SHEET_ID as GOOGLE_SHEET_ID, _find_creds

# Configure logging
logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# ---------------------
# FastAPI App
# ---------------------

app = FastAPI(
    title="Energybae Solar Load Calculator",
    description="Upload electricity bills → Get solar system recommendations",
    version="1.0.0",
)

# CORS — allow frontend access
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve frontend static files
FRONTEND_DIR = Path(__file__).parent.parent / "frontend"
if FRONTEND_DIR.exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIR / "assets")), name="assets")
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


# ---------------------
# Endpoints
# ---------------------

@app.get("/", response_class=HTMLResponse)
async def serve_frontend():
    """Serve the frontend HTML page."""
    index_path = FRONTEND_DIR / "index.html"
    if index_path.exists():
        return HTMLResponse(content=index_path.read_text(), status_code=200)
    return HTMLResponse(
        content="<h1>Energybae Solar Load Calculator</h1><p>Frontend not found.</p>",
        status_code=200,
    )


@app.get("/api/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "service": "Energybae Solar Load Calculator",
        "groq_configured": bool(settings.GROQ_API_KEY),
        "template_exists": Path(settings.TEMPLATE_PATH).exists(),
        "google_sheet_id": GOOGLE_SHEET_ID,
        "google_sheet_creds_found": bool(_find_creds()),
    }


@app.post("/api/upload", response_model=UploadResponse)
async def upload_bill(file: UploadFile = File(...)):
    """
    Upload an electricity bill file for processing.

    Accepts PDF, JPG, JPEG, PNG files up to 10MB.
    Returns extracted data and a downloadable Excel filename.
    """
    # Validate file extension
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided")

    ext = Path(file.filename).suffix.lower().lstrip(".")
    if ext not in settings.allowed_extensions_list:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type: .{ext}. Allowed: {', '.join(settings.allowed_extensions_list)}",
        )

    # Read file content
    content = await file.read()

    # Validate file size
    if len(content) > settings.max_file_size_bytes:
        raise HTTPException(
            status_code=400,
            detail=f"File too large. Maximum size: {settings.MAX_FILE_SIZE_MB}MB",
        )

    # Check if Groq API key is configured
    if not settings.GROQ_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="GROQ_API_KEY not configured. Please set it in the .env file.",
        )

    # Save uploaded file
    file_id = uuid.uuid4().hex[:8]
    upload_filename = f"{file_id}_{file.filename}"
    upload_path = os.path.join(settings.UPLOAD_DIR, upload_filename)

    with open(upload_path, "wb") as f:
        f.write(content)

    logger.info(f"File uploaded: {file.filename} → {upload_filename} ({len(content)} bytes)")

    try:
        # Process through LangGraph pipeline
        try:
            result = await asyncio.wait_for(
                process_bill(upload_path),
                timeout=settings.UPLOAD_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            return UploadResponse(
                success=False,
                message="Processing timed out. Please try again (free-tier servers can be slow).",
            )

        if not result.success:
            return UploadResponse(
                success=False,
                message=f"Extraction failed: {result.error}",
                extraction_method=result.extraction_method,
            )

        # Get the Excel filename from the output directory
        excel_filename = None
        sheet_url = None
        if result.data:
            # The pipeline already created the Excel file
            output_dir = Path(settings.OUTPUT_DIR)
            excel_files = sorted(output_dir.glob("solar_analysis_*.xlsx"), key=os.path.getmtime, reverse=True)
            if excel_files:
                excel_filename = excel_files[0].name

            # Also prepare Google Sheet updates
            try:
                sheet_result = await update_google_sheet(result.data)
                if sheet_result.get("success"):
                    sheet_url = sheet_result.get("sheet_url")
                    logger.info(f"Google Sheet: {sheet_result.get('cells_updated')} cells prepared")
                else:
                    sheet_url = sheet_result.get("sheet_url")
                    logger.warning(f"Google Sheet update failed: {sheet_result.get('error')}")
            except Exception as sheet_err:
                logger.warning(f"Google Sheet error (non-fatal): {sheet_err}")
                sheet_url = "https://docs.google.com/spreadsheets/d/1bJO0jp1uaFPs0Gu0NfZNV9-kHXm8Wd0bylW7c8srrwU/edit"

        return UploadResponse(
            success=True,
            message="Bill processed successfully! Solar load analysis ready for download.",
            extracted_data=result.data.model_dump() if result.data else None,
            excel_filename=excel_filename,
            confidence_score=result.data.confidence_score if result.data else None,
            extraction_method=result.extraction_method,
            sheet_url=sheet_url,
        )

    except Exception as e:
        logger.error(f"Processing error: {e}", exc_info=True)
        return UploadResponse(
            success=False,
            message=f"Processing error: {str(e)}",
        )

    finally:
        # Clean up uploaded file (optional — keep for debugging)
        pass


@app.get("/api/download/{filename}")
async def download_excel(filename: str):
    """Download a generated Excel file."""
    file_path = os.path.join(settings.OUTPUT_DIR, filename)

    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="File not found")

    # Security: ensure the path is within output dir
    if not os.path.abspath(file_path).startswith(os.path.abspath(settings.OUTPUT_DIR)):
        raise HTTPException(status_code=403, detail="Access denied")

    return FileResponse(
        path=file_path,
        filename=filename,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


# ---------------------
# Startup Event
# ---------------------

@app.on_event("startup")
async def startup_event():
    """Validate configuration on startup."""
    logger.info("=" * 60)
    logger.info("  Energybae Solar Load Calculator — Starting Up")
    logger.info("=" * 60)

    if not settings.GROQ_API_KEY:
        logger.warning("⚠️  GROQ_API_KEY not set! Set it in .env file.")
    else:
        logger.info("✅ Groq API key configured")

    if Path(settings.TEMPLATE_PATH).exists():
        logger.info("✅ Excel template found")
    else:
        logger.error("❌ Excel template not found at: %s", settings.TEMPLATE_PATH)

    logger.info(f"📁 Upload dir: {settings.UPLOAD_DIR}")
    logger.info(f"📁 Output dir: {settings.OUTPUT_DIR}")
    logger.info(f"🌐 Frontend dir: {FRONTEND_DIR}")
    logger.info("=" * 60)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.DEBUG,
    )
