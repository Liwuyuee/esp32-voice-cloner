"""ESP32 Voice Cloner — FastAPI 后端服务

一键声音克隆 + 配置生成的 Web API。"""

import os
import json
import uuid
import logging
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware

from cloner import VoiceCloner
from config_generator import ConfigGenerator

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="ESP32 Voice Cloner", version="1.0.0")

# CORS — 允许本地前端调用
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = Path("uploads")
OUTPUT_DIR = Path("outputs")
UPLOAD_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)

cloner = VoiceCloner()
config_gen = ConfigGenerator()


@app.get("/")
def root():
    return {
        "name": "ESP32 Voice Cloner API",
        "version": "1.0.0",
        "endpoints": {
            "POST /clone": "上传音频并克隆声音",
            "GET /voices": "列出已克隆的声音",
            "GET /voice/{voice_id}": "获取声音详情和配置文件",
            "GET /config/{voice_id}": "下载 xiaozhi-esp32 配置文件",
        },
    }


@app.post("/clone")
async def clone_voice(
    file: UploadFile = File(...),
    name: str = Form("my_voice"),
    provider: str = Form("cosyvoice"),
):
    """上传录音 → 克隆声音 → 生成配置"""
    voice_id = str(uuid.uuid4())[:8]
    file_ext = file.filename.split(".")[-1] if "." in file.filename else "wav"
    audio_path = UPLOAD_DIR / f"{voice_id}.{file_ext}"

    # 保存上传的音频
    content = await file.read()
    audio_path.write_bytes(content)
    logger.info(f"Saved audio: {audio_path} ({len(content)} bytes)")

    # 克隆声音
    try:
        result = cloner.clone(audio_path, name=name, provider=provider)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Voice cloning failed: {str(e)}")

    # 生成 xiaozhi-esp32 配置文件
    config = config_gen.generate(
        voice_id=voice_id,
        voice_name=name,
        clone_result=result,
        provider=provider,
    )

    # 保存配置
    config_path = OUTPUT_DIR / f"{voice_id}_profile.json"
    config_path.write_text(json.dumps(config, indent=2, ensure_ascii=False))
    logger.info(f"Config saved: {config_path}")

    # 保存元信息
    meta = {
        "voice_id": voice_id,
        "name": name,
        "provider": provider,
        "created_at": str(uuid.uuid4())[:8],  # placeholder timestamp
        "config_file": f"{voice_id}_profile.json",
    }
    meta_path = OUTPUT_DIR / f"{voice_id}_meta.json"
    meta_path.write_text(json.dumps(meta, indent=2))

    return JSONResponse({
        "success": True,
        "voice_id": voice_id,
        "name": name,
        "provider": provider,
        "config_file": f"{voice_id}_profile.json",
        "config": config,
        "message": "Voice cloned successfully! "
                   f"Download config at /config/{voice_id}",
    })


@app.get("/voices")
def list_voices():
    """列出所有已克隆的声音"""
    voices = []
    for meta_file in OUTPUT_DIR.glob("*_meta.json"):
        try:
            meta = json.loads(meta_file.read_text())
            voices.append(meta)
        except json.JSONDecodeError:
            continue
    return {"voices": voices}


@app.get("/voice/{voice_id}")
def get_voice(voice_id: str):
    """获取声音详情"""
    meta_path = OUTPUT_DIR / f"{voice_id}_meta.json"
    config_path = OUTPUT_DIR / f"{voice_id}_profile.json"

    if not meta_path.exists():
        raise HTTPException(status_code=404, detail="Voice not found")

    meta = json.loads(meta_path.read_text())
    config = json.loads(config_path.read_text()) if config_path.exists() else {}

    return {"meta": meta, "config": config}


@app.get("/config/{voice_id}")
def download_config(voice_id: str):
    """下载 xiaozhi-esp32 配置文件"""
    config_path = OUTPUT_DIR / f"{voice_id}_profile.json"
    if not config_path.exists():
        raise HTTPException(status_code=404, detail="Config not found")
    return FileResponse(
        config_path,
        media_type="application/json",
        filename=f"voice_{voice_id}_profile.json",
    )


@app.get("/play/{voice_id}")
def play_sample(voice_id: str):
    """试听克隆后的声音样本（如果有合成样例）"""
    sample_path = OUTPUT_DIR / f"{voice_id}_sample.wav"
    if not sample_path.exists():
        raise HTTPException(status_code=404, detail="Sample not found")
    return FileResponse(sample_path, media_type="audio/wav")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
