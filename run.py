"""Convenient launcher for ESP32 Voice Cloner."""

from __future__ import annotations

import os
from pathlib import Path

import uvicorn
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

if __name__ == "__main__":
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    print(f"Starting ESP32 Voice Cloner at http://{host}:{port}")
    uvicorn.run("backend.main:app", host=host, port=port, reload=False)
