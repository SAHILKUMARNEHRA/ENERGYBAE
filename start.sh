#!/bin/bash
# Energybae Solar Load Calculator — Launch Script
echo "🌞 Starting Energybae Solar Load Calculator..."
echo ""

cd "$(dirname "$0")/backend"

# Check Python
if ! command -v python3 &> /dev/null; then
    echo "❌ Python3 not found. Please install Python 3.10+"
    exit 1
fi

echo "✅ Python3 found: $(python3 --version)"

# Check if dependencies are installed
python3 -c "import fastapi, langgraph, langchain_groq, openpyxl" 2>/dev/null
if [ $? -ne 0 ]; then
    echo "📦 Installing dependencies..."
    pip3 install -r requirements.txt
fi

echo ""
PORT="${PORT:-8000}"
echo "🚀 Starting server at http://localhost:${PORT}"
echo "   Press Ctrl+C to stop"
echo ""

python3 -m uvicorn app:app --host 0.0.0.0 --port "$PORT" --reload
