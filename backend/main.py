"""ESP32 Voice Cloner — FastAPI backend & static web host."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import uuid
from pathlib import Path
from typing import Any, Optional

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

try:
    from .audio_utils import AudioValidationError, prepare_reference_audio
    from .cloner import (
        DEFAULT_SAMPLE_TEXT,
        ClonerConfigError,
        ClonerUpstreamError,
        VoiceCloner,
    )
    from .config_generator import ConfigGenerator
except ImportError:
    from audio_utils import AudioValidationError, prepare_reference_audio
    from cloner import (
        DEFAULT_SAMPLE_TEXT,
        ClonerConfigError,
        ClonerUpstreamError,
        VoiceCloner,
    )
    from config_generator import ConfigGenerator

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = PROJECT_ROOT / "web"
VOICE_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{1,32}$")

load_dotenv(PROJECT_ROOT / ".env")
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class SynthesizeRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=300)
    api_key: Optional[str] = None
    api_base: Optional[str] = None
    speed: float = Field(default=1.0, ge=0.5, le=2.0)


def _validate_voice_id(voice_id: str) -> str:
    if not VOICE_ID_PATTERN.match(voice_id or ""):
        raise HTTPException(status_code=400, detail="无效的 voice_id。")
    return voice_id


def _load_meta(voices_dir: Path, voice_id: str) -> dict[str, Any]:
    voice_dir = voices_dir / voice_id
    meta_path = voice_dir / "meta.json"
    if not meta_path.exists():
        raise HTTPException(status_code=404, detail="未找到该音色记录。")
    try:
        return json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=500, detail=f"读取音色元数据失败：{exc}") from exc


def _build_voice_response(meta: dict[str, Any], profile: dict[str, Any], config_yaml: str) -> dict[str, Any]:
    voice_id = meta["voice_id"]
    sample_url = f"/api/voices/{voice_id}/sample.wav" if meta.get("sample_generated") else None
    ref_url = f"/api/voices/{voice_id}/reference.wav" if meta.get("reference_file") else None
    return {
        "success": True,
        "voice_id": voice_id,
        "name": meta.get("name"),
        "provider": meta.get("provider"),
        "status": meta.get("status"),
        "model": meta.get("model"),
        "remote_voice_id": meta.get("remote_voice_id"),
        "reference_text": meta.get("reference_text", ""),
        "sample_text": meta.get("sample_text", DEFAULT_SAMPLE_TEXT),
        "sample_generated": bool(meta.get("sample_generated")),
        "created_at": meta.get("created_at"),
        "audio_info": meta.get("audio_info", {}),
        "note": meta.get("note", ""),
        "tts_module": meta.get("tts_module"),
        "deploy_steps": profile.get("xiaozhi_server", {}).get("deploy_steps", []),
        "config_yaml": config_yaml,
        "config": profile,
        "sample_url": sample_url,
        "reference_url": ref_url,
        "download_yaml_url": f"/api/voices/{voice_id}/config.yaml",
        "download_json_url": f"/api/voices/{voice_id}/profile.json",
    }


def create_app(
    data_dir: Optional[Path] = None,
    cloner: Optional[VoiceCloner] = None,
) -> FastAPI:
    app = FastAPI(title="ESP32 Voice Cloner", version="2.0.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    storage_root = (data_dir or (PROJECT_ROOT / "data")).resolve()
    voices_dir = storage_root / "voices"
    voices_dir.mkdir(parents=True, exist_ok=True)

    voice_cloner = cloner or VoiceCloner()
    config_gen = ConfigGenerator()

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/status")
    def api_status() -> dict[str, Any]:
        status = voice_cloner.get_provider_status()
        status["version"] = "2.0.0"
        return status

    async def _handle_clone(
        file: UploadFile,
        name: str,
        provider: str,
        reference_text: str,
        sample_text: str,
        api_key: Optional[str],
        api_base: Optional[str],
        model: Optional[str],
    ) -> JSONResponse:
        voice_id = uuid.uuid4().hex[:8]
        voice_dir = voices_dir / voice_id
        voice_dir.mkdir(parents=True, exist_ok=True)
        normalized_provider = (provider or "siliconflow").strip().lower()
        clean_name = (name or "我的声音").strip()[:40] or "我的声音"
        clean_ref_text = (reference_text or "").strip()
        clean_sample_text = (sample_text or DEFAULT_SAMPLE_TEXT).strip()

        try:
            raw_bytes = await file.read()
            audio_info = prepare_reference_audio(
                raw_bytes=raw_bytes,
                filename=file.filename or "recording.wav",
                dest_stem=voice_dir / "reference",
                require_wav=False,
            )
            sample_path = voice_dir / "sample.wav"
            clone_result = voice_cloner.clone(
                voice_id=voice_id,
                audio_path=audio_info.path,
                name=clean_name,
                provider=normalized_provider,
                reference_text=clean_ref_text,
                sample_text=clean_sample_text,
                sample_output_path=sample_path,
                api_key=api_key,
                api_base=api_base,
                model=model,
            )
            generated = config_gen.generate(
                voice_id=voice_id,
                voice_name=clean_name,
                clone_result=clone_result,
                provider=normalized_provider,
                reference_text=clean_ref_text,
                reference_filename=(
                    f"voice_{voice_id}_ref{audio_info.path.suffix.lower()}"
                ),
            )
        except (AudioValidationError, ClonerConfigError) as exc:
            shutil.rmtree(voice_dir, ignore_errors=True)
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except ClonerUpstreamError as exc:
            shutil.rmtree(voice_dir, ignore_errors=True)
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except Exception as exc:
            shutil.rmtree(voice_dir, ignore_errors=True)
            logger.exception("Unexpected error during voice cloning")
            raise HTTPException(status_code=500, detail=f"克隆处理失败：{exc}") from exc

        profile = generated["profile"]
        config_yaml = generated["config_yaml"]
        sample_generated = bool(clone_result.get("sample_generated")) and sample_path.exists()

        (voice_dir / "profile.json").write_text(
            json.dumps(profile, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (voice_dir / "config.yaml").write_text(config_yaml, encoding="utf-8")

        meta = {
            "voice_id": voice_id,
            "name": clean_name,
            "provider": normalized_provider,
            "status": clone_result.get("status", "ready"),
            "model": clone_result.get("model"),
            "remote_voice_id": clone_result.get("remote_voice_id"),
            "reference_text": clean_ref_text,
            "sample_text": clean_sample_text,
            "sample_generated": sample_generated,
            "reference_file": audio_info.path.name,
            "tts_module": generated["tts_module"],
            "created_at": generated["created_at"],
            "note": clone_result.get("note", ""),
            "audio_info": {
                "format": audio_info.format,
                "size_bytes": audio_info.size_bytes,
                "duration_sec": audio_info.duration_sec,
                "sample_rate": audio_info.sample_rate,
                "channels": audio_info.channels,
                "normalized": audio_info.normalized,
            },
        }
        (voice_dir / "meta.json").write_text(
            json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8"
        )

        return JSONResponse(_build_voice_response(meta, profile, config_yaml))

    @app.post("/api/clone")
    async def api_clone(
        file: UploadFile = File(...),
        name: str = Form("我的声音"),
        provider: str = Form("siliconflow"),
        reference_text: str = Form(""),
        sample_text: str = Form(DEFAULT_SAMPLE_TEXT),
        api_key: Optional[str] = Form(None),
        api_base: Optional[str] = Form(None),
        model: Optional[str] = Form(None),
    ) -> JSONResponse:
        return await _handle_clone(file, name, provider, reference_text, sample_text, api_key, api_base, model)

    @app.post("/clone")
    async def legacy_clone(
        file: UploadFile = File(...),
        name: str = Form("我的声音"),
        provider: str = Form("siliconflow"),
        reference_text: str = Form(""),
        sample_text: str = Form(DEFAULT_SAMPLE_TEXT),
        api_key: Optional[str] = Form(None),
        api_base: Optional[str] = Form(None),
        model: Optional[str] = Form(None),
    ) -> JSONResponse:
        return await _handle_clone(file, name, provider, reference_text, sample_text, api_key, api_base, model)

    @app.post("/api/voices/{voice_id}/synthesize")
    def api_synthesize(voice_id: str, body: SynthesizeRequest) -> JSONResponse:
        vid = _validate_voice_id(voice_id)
        meta = _load_meta(voices_dir, vid)
        voice_dir = voices_dir / vid
        sample_path = voice_dir / "sample.wav"
        ref_file = meta.get("reference_file")
        ref_path = voice_dir / ref_file if ref_file else None

        try:
            voice_cloner.synthesize(
                provider=meta.get("provider", ""),
                text=body.text,
                output_path=sample_path,
                remote_voice_id=meta.get("remote_voice_id", ""),
                audio_path=ref_path,
                reference_text=meta.get("reference_text", ""),
                api_key=body.api_key,
                api_base=body.api_base,
                model=meta.get("model"),
                speed=body.speed,
            )
        except ClonerConfigError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except ClonerUpstreamError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        meta["sample_generated"] = True
        meta["sample_text"] = body.text.strip()
        (voice_dir / "meta.json").write_text(
            json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        return JSONResponse(
            {
                "success": True,
                "voice_id": vid,
                "sample_url": f"/api/voices/{vid}/sample.wav",
                "sample_text": meta["sample_text"],
            }
        )

    def _list_voices() -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        for meta_path in voices_dir.glob("*/meta.json"):
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                items.append(
                    {
                        "voice_id": meta.get("voice_id"),
                        "name": meta.get("name"),
                        "provider": meta.get("provider"),
                        "status": meta.get("status"),
                        "model": meta.get("model"),
                        "created_at": meta.get("created_at"),
                        "sample_generated": bool(meta.get("sample_generated")),
                        "sample_url": (
                            f"/api/voices/{meta['voice_id']}/sample.wav"
                            if meta.get("sample_generated")
                            else None
                        ),
                    }
                )
            except (OSError, json.JSONDecodeError, KeyError):
                continue
        items.sort(key=lambda x: x.get("created_at") or "", reverse=True)
        return {"voices": items}

    @app.get("/api/voices")
    def api_list_voices() -> dict[str, Any]:
        return _list_voices()

    @app.get("/voices")
    def legacy_list_voices() -> dict[str, Any]:
        return _list_voices()

    def _get_voice(voice_id: str) -> dict[str, Any]:
        vid = _validate_voice_id(voice_id)
        meta = _load_meta(voices_dir, vid)
        voice_dir = voices_dir / vid
        profile_path = voice_dir / "profile.json"
        yaml_path = voice_dir / "config.yaml"
        profile = json.loads(profile_path.read_text(encoding="utf-8")) if profile_path.exists() else {}
        config_yaml = yaml_path.read_text(encoding="utf-8") if yaml_path.exists() else ""
        return _build_voice_response(meta, profile, config_yaml)

    @app.get("/api/voices/{voice_id}")
    def api_get_voice(voice_id: str) -> dict[str, Any]:
        return _get_voice(voice_id)

    @app.get("/voice/{voice_id}")
    def legacy_get_voice(voice_id: str) -> dict[str, Any]:
        return _get_voice(voice_id)

    @app.get("/api/voices/{voice_id}/config.yaml")
    def api_download_yaml(voice_id: str) -> FileResponse:
        vid = _validate_voice_id(voice_id)
        yaml_path = voices_dir / vid / "config.yaml"
        if not yaml_path.exists():
            raise HTTPException(status_code=404, detail="未找到 YAML 配置。")
        return FileResponse(
            yaml_path,
            media_type="application/x-yaml; charset=utf-8",
            filename=f"xiaozhi_{vid}_config.yaml",
        )

    def _download_profile(voice_id: str) -> FileResponse:
        vid = _validate_voice_id(voice_id)
        profile_path = voices_dir / vid / "profile.json"
        if not profile_path.exists():
            raise HTTPException(status_code=404, detail="未找到 profile.json。")
        return FileResponse(
            profile_path,
            media_type="application/json; charset=utf-8",
            filename=f"voice_{vid}_profile.json",
        )

    @app.get("/api/voices/{voice_id}/profile.json")
    def api_download_profile(voice_id: str) -> FileResponse:
        return _download_profile(voice_id)

    @app.get("/config/{voice_id}")
    def legacy_download_profile(voice_id: str) -> FileResponse:
        return _download_profile(voice_id)

    def _get_sample(voice_id: str) -> FileResponse:
        vid = _validate_voice_id(voice_id)
        sample_path = voices_dir / vid / "sample.wav"
        if not sample_path.exists():
            raise HTTPException(status_code=404, detail="当前音色暂无试听音频。")
        return FileResponse(sample_path, media_type="audio/wav", filename=f"voice_{vid}_sample.wav")

    @app.get("/api/voices/{voice_id}/sample.wav")
    def api_get_sample(voice_id: str) -> FileResponse:
        return _get_sample(voice_id)

    @app.get("/play/{voice_id}")
    def legacy_get_sample(voice_id: str) -> FileResponse:
        return _get_sample(voice_id)

    @app.get("/api/voices/{voice_id}/reference.wav")
    def api_get_reference(voice_id: str) -> FileResponse:
        vid = _validate_voice_id(voice_id)
        meta = _load_meta(voices_dir, vid)
        ref_file = meta.get("reference_file")
        if not ref_file:
            raise HTTPException(status_code=404, detail="未找到参考音频。")
        ref_path = voices_dir / vid / ref_file
        if not ref_path.exists():
            raise HTTPException(status_code=404, detail="参考音频文件不存在。")
        suffix = ref_path.suffix.lower()
        media_type = "audio/wav" if suffix == ".wav" else ("audio/mpeg" if suffix == ".mp3" else "application/octet-stream")
        return FileResponse(ref_path, media_type=media_type, filename=f"voice_{vid}_ref{suffix}")

    @app.delete("/api/voices/{voice_id}")
    def api_delete_voice(voice_id: str) -> dict[str, Any]:
        vid = _validate_voice_id(voice_id)
        voice_dir = voices_dir / vid
        if not voice_dir.exists():
            raise HTTPException(status_code=404, detail="未找到该音色记录。")
        shutil.rmtree(voice_dir)
        return {"success": True, "voice_id": vid}

    if WEB_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

        @app.get("/", include_in_schema=False)
        def serve_index() -> FileResponse:
            return FileResponse(WEB_DIR / "index.html")

        @app.get("/style.css", include_in_schema=False)
        def serve_css() -> FileResponse:
            return FileResponse(WEB_DIR / "style.css", media_type="text/css")

        @app.get("/recorder.js", include_in_schema=False)
        def serve_js() -> FileResponse:
            return FileResponse(WEB_DIR / "recorder.js", media_type="application/javascript")
    else:
        @app.get("/", include_in_schema=False)
        def serve_missing_web() -> PlainTextResponse:
            return PlainTextResponse("web/ directory not found", status_code=404)

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host=host, port=port)
