# Energybae Solar Load Calculator

Tool for analyzing MSEDCL electricity bills and generating solar panel recommendations. Upload your bill and get analysis with consumption data, recommended solar setup, and an Excel report.

## Features

- Upload MSEDCL electricity bills (PDF, JPG, PNG)
- Extracts consumer info, units consumed, bill amount, monthly history
- Supports both residential and industrial MSEDCL bill formats
- Auto-updates Google Sheets with extracted data
- Downloads detailed Excel analysis report
- Handles blurry/low-quality bill images

## Tech Stack

- **Backend**: FastAPI + Python
- **Extraction**: pdfplumber + Pillow + Tesseract OCR
- **Excel**: openpyxl
- **Google Sheets**: gspread
- **Frontend**: Vanilla HTML/CSS/JS

## Quick Start

### 1. Clone and install

```bash
git clone https://github.com/SAHILKUMARNEHRA/ENERGYBAE.git
cd ENERGYBAE
pip3 install fastapi uvicorn pdfplumber Pillow langchain-groq langgraph pydantic-settings python-dotenv openpyxl gspread google-auth
```

### 2. Set up environment

```bash
cp .env.example .env
# Edit .env with required environment variables
```

### 3. Google Sheets setup (optional)

```bash
# Follow instructions in setup_sheets.py
python3 setup_sheets.py --test
```

### 4. Run

```bash
bash start.sh
# Or: cd backend && python3 -m uvicorn app:app --host 0.0.0.0 --port 8000 --reload
```

Open http://localhost:8000

## Project Structure

```
solar-bill-automation/
├── backend/
│   ├── app.py                    # FastAPI application
│   ├── config.py                 # Configuration management
│   ├── ai_pipeline/
│   │   ├── langgraph_agent.py    # LangGraph extraction pipeline
│   │   ├── prompts.py           # MSEDCL-specific extraction prompts
│   │   └── schemas.py           # Pydantic data models
│   ├── extractors/
│   │   ├── pdf_extractor.py     # PDF text extraction
│   │   ├── image_extractor.py   # Vision-based image extraction
│   │   └── ocr_processor.py     # Tesseract OCR fallback
│   └── excel_handler/
│       ├── template_filler.py   # Excel template population
│       └── sheets_integration.py # Google Sheets auto-update
├── frontend/
│   ├── index.html               # Main UI
│   ├── styles.css               # Energybae-themed styles
│   └── app.js                   # Frontend logic
├── templates/                   # Excel template
├── credentials/                 # Google service account (gitignored)
├── setup_sheets.py             # Google Sheets setup helper
├── start.sh                    # Startup script
└── .env.example                # Environment template
```

## Supported Bill Formats

- MSEDCL residential (90/LT I Res 1-Phase)
- MSEDCL industrial (37 LT VB I)
- Both Marathi and English labels supported
- Handles various image qualities (clear, blurry, photographed)

## Deploy

### Backend (Render)

- Deploy from GitHub using the included `render.yaml` blueprint.
- Set environment variables:
  - `GROQ_API_KEY`
  - `GOOGLE_SHEET_ID` (default is set in `render.yaml`)

### Frontend (Vercel)

- Deploy the `frontend/` directory on Vercel.
- Set environment variable:
  - `RENDER_BACKEND_URL` = your Render service URL (example: `https://your-service.onrender.com`)
- The frontend uses Vercel serverless functions in `frontend/api/` to proxy `/api/*` requests to Render.

## License

MIT
