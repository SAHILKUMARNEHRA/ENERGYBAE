#!/bin/bash
set -e

cd /Users/sahilkumar/Downloads/anti/solar-bill-automation

echo "=== Initializing Git ==="
git init

echo "=== Adding files ==="
git add -A

echo "=== Files staged ==="
git status --short

echo "=== Committing ==="
git commit -m "Add solar bill extraction with AI pipeline and Google Sheets sync

- MSEDCL bill data extraction using Groq LLM (Llama 3.3 70B)
- Vision-based extraction for bill images (Llama 3.2 11B)
- LangGraph pipeline with retry logic and fallback models
- Google Sheets integration with auto-update (gspread)
- Excel report generation with solar load calculations
- Responsive frontend with Energybae branding
- Support for residential and industrial bill formats"

echo "=== Setting up remote ==="
git branch -M main
git remote add origin https://github.com/SAHILKUMARNEHRA/ENERGYBAE.git 2>/dev/null || git remote set-url origin https://github.com/SAHILKUMARNEHRA/ENERGYBAE.git

echo "=== Pushing to GitHub ==="
git push -u origin main --force

echo ""
echo "=== DONE! Code pushed to https://github.com/SAHILKUMARNEHRA/ENERGYBAE ==="
