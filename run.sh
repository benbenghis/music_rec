#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"

if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
fi

source venv/bin/activate

echo "Installing dependencies..."
pip install -q -r backend/requirements.txt

if [ ! -f ".env" ]; then
    echo ""
    echo "ERROR: .env file not found."
    echo "Copy .env.example to .env and fill in your Spotify credentials:"
    echo "  cp .env.example .env"
    echo ""
    echo "Get credentials at https://developer.spotify.com/dashboard"
    exit 1
fi

echo ""
echo "Starting SoundPrint on http://localhost:8000"
echo ""
uvicorn backend.app:app --host 0.0.0.0 --port 8000 --reload
