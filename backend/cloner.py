"""Voice cloning & synthesis backends for ESP32 Voice Cloner."""

from __future__ import annotations

import base64
import logging
import mimetypes
import os
import re
import shutil
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

DEFAULT_SILICONFLOW_BASE = "https://api.siliconflow.cn/v1"
DEFAULT_SILICONFLOW_MODEL = "FunAudioLLM/CosyVoice2-0.5B"
DEFAULT_FISHSPEECH_BASE = "http://127.0.0.1:8080"
DEFAULT_SAMPLE_TEXT = "你好，我是你的小智语音助手，现在我已经用上克隆后的声音啦。"


class ClonerConfigError(ValueError):
    """Raised when required provider credentials or parameters are missing/invalid."""


class ClonerUpstreamError(RuntimeError):
    """Raised when an upstream cloning or TTS API request fails."""


def sanitize_custom_name(name: str, fallback: str) -> str:
    """Create a SiliconFlow-safe customName matching [a-zA-Z0-9_-]{1,32}."""
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", (name or "").strip()).strip("_-")
    if not cleaned:
        cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", fallback).strip("_-") or "voice"
    return cleaned[:32]


def _extract_error_detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
        if isinstance(payload, dict):
            return str(payload.get("message") or payload.get("detail") or payload.get("error") or payload)
    except ValueError:
        pass
    return (response.text or "").strip()[:300]


def _guess_audio_mime(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".wav":
        return "audio/wav"
    if ext == ".mp3":
        return "audio/mpeg"
    if ext == ".m4a":
        return "audio/mp4"
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "application/octet-stream"


class VoiceCloner:
    """Unified voice cloning & audition interface."""

    def __init__(self, http_client: Optional[httpx.Client] = None) -> None:
        self._http_client = http_client

    def _client(self, timeout: float = 60.0, url: str = "") -> tuple[httpx.Client, bool]:
        if self._http_client is not None:
            return self._http_client, False
        host = (urlparse(url).hostname or "").lower() if url else ""
        # Never route local loopback services (e.g. local FishSpeech) through HTTP proxy.
        trust_env = host not in {"127.0.0.1", "localhost", "::1"}
        return httpx.Client(timeout=timeout, trust_env=trust_env), True

    def get_provider_status(self) -> dict[str, Any]:
        sf_configured = bool(os.getenv("SILICONFLOW_API_KEY", "").strip())
        fs_base = os.getenv("FISHSPEECH_API_BASE", DEFAULT_FISHSPEECH_BASE).strip() or DEFAULT_FISHSPEECH_BASE
        return {
            "siliconflow_configured": sf_configured,
            "siliconflow_api_base": os.getenv("SILICONFLOW_API_BASE", DEFAULT_SILICONFLOW_BASE).strip()
            or DEFAULT_SILICONFLOW_BASE,
            "siliconflow_model": os.getenv("SILICONFLOW_MODEL", DEFAULT_SILICONFLOW_MODEL).strip()
            or DEFAULT_SILICONFLOW_MODEL,
            "fishspeech_api_base": fs_base,
            "fishspeech_key_configured": bool(os.getenv("FISHSPEECH_API_KEY", "").strip()),
            "ffmpeg_available": shutil.which("ffmpeg") is not None,
            "default_provider": "siliconflow" if sf_configured else "mock",
        }

    def clone(
        self,
        voice_id: str,
        audio_path: Path,
        name: str,
        provider: str,
        reference_text: str,
        sample_text: str = DEFAULT_SAMPLE_TEXT,
        sample_output_path: Optional[Path] = None,
        api_key: Optional[str] = None,
        api_base: Optional[str] = None,
        model: Optional[str] = None,
        speed: float = 1.0,
    ) -> dict[str, Any]:
        provider = (provider or "siliconflow").strip().lower()
        sample_text = (sample_text or DEFAULT_SAMPLE_TEXT).strip()
        reference_text = (reference_text or "").strip()

        if provider == "siliconflow":
            return self._clone_siliconflow(
                voice_id=voice_id,
                audio_path=audio_path,
                name=name,
                reference_text=reference_text,
                sample_text=sample_text,
                sample_output_path=sample_output_path,
                api_key=api_key,
                api_base=api_base,
                model=model,
                speed=speed,
            )
        if provider == "fishspeech":
            return self._clone_fishspeech(
                voice_id=voice_id,
                audio_path=audio_path,
                name=name,
                reference_text=reference_text,
                sample_text=sample_text,
                sample_output_path=sample_output_path,
                api_key=api_key,
                api_base=api_base,
            )
        if provider == "mock":
            return self._clone_mock(voice_id=voice_id, name=name, model=model)
        raise ClonerConfigError(f"不支持的克隆引擎：{provider}（可选：siliconflow / fishspeech / mock）。")

    def synthesize(
        self,
        provider: str,
        text: str,
        output_path: Path,
        remote_voice_id: str = "",
        audio_path: Optional[Path] = None,
        reference_text: str = "",
        api_key: Optional[str] = None,
        api_base: Optional[str] = None,
        model: Optional[str] = None,
        speed: float = 1.0,
    ) -> Path:
        provider = (provider or "").strip().lower()
        text = (text or "").strip()
        if not text:
            raise ClonerConfigError("试听文本不能为空。")
        if len(text) > 300:
            raise ClonerConfigError("单次试听文本请控制在 300 字以内。")

        if provider == "siliconflow":
            resolved_key = (api_key or os.getenv("SILICONFLOW_API_KEY", "")).strip()
            if not resolved_key:
                raise ClonerConfigError("未配置 SILICONFLOW_API_KEY，请在页面填写 API Key 或在 .env 中设置。")
            resolved_base = (api_base or os.getenv("SILICONFLOW_API_BASE", DEFAULT_SILICONFLOW_BASE)).strip().rstrip("/")
            resolved_model = (model or os.getenv("SILICONFLOW_MODEL", DEFAULT_SILICONFLOW_MODEL)).strip()
            if not remote_voice_id:
                raise ClonerConfigError("缺少硅基流动音色 URI，无法合成试听。")
            self._synthesize_siliconflow(
                api_base=resolved_base,
                api_key=resolved_key,
                model=resolved_model,
                voice_uri=remote_voice_id,
                text=text,
                output_path=output_path,
                speed=speed,
            )
            return output_path

        if provider == "fishspeech":
            resolved_base = (api_base or os.getenv("FISHSPEECH_API_BASE", DEFAULT_FISHSPEECH_BASE)).strip().rstrip("/")
            resolved_key = (api_key or os.getenv("FISHSPEECH_API_KEY", "")).strip()
            if audio_path is None or not audio_path.exists():
                raise ClonerConfigError("缺少参考音频文件，无法调用 FishSpeech 合成。")
            self._synthesize_fishspeech(
                api_base=resolved_base,
                api_key=resolved_key,
                audio_path=audio_path,
                reference_text=reference_text,
                text=text,
                output_path=output_path,
            )
            return output_path

        raise ClonerConfigError("演示预览模式未连接真实 TTS 接口，无法生成试听音频。")

    # ─── SiliconFlow CosyVoice2 ──────────────────────────────────

    def _clone_siliconflow(
        self,
        voice_id: str,
        audio_path: Path,
        name: str,
        reference_text: str,
        sample_text: str,
        sample_output_path: Optional[Path],
        api_key: Optional[str],
        api_base: Optional[str],
        model: Optional[str],
        speed: float,
    ) -> dict[str, Any]:
        resolved_key = (api_key or os.getenv("SILICONFLOW_API_KEY", "")).strip()
        if not resolved_key:
            raise ClonerConfigError(
                "未配置 SILICONFLOW_API_KEY，请在页面填写 API Key 或在 .env 中设置，也可切换为「演示预览模式」体验流程。"
            )
        if not reference_text:
            raise ClonerConfigError("请填写与录音内容一致的参考文本（reference_text），以提升 CosyVoice2 克隆效果。")

        resolved_base = (api_base or os.getenv("SILICONFLOW_API_BASE", DEFAULT_SILICONFLOW_BASE)).strip().rstrip("/")
        resolved_model = (model or os.getenv("SILICONFLOW_MODEL", DEFAULT_SILICONFLOW_MODEL)).strip()
        custom_name = sanitize_custom_name(name, fallback=f"voice_{voice_id}")
        upload_url = f"{resolved_base}/uploads/audio/voice"

        client, should_close = self._client(timeout=60.0, url=upload_url)
        try:
            audio_bytes = audio_path.read_bytes()
            files = {
                "file": (audio_path.name, audio_bytes, _guess_audio_mime(audio_path)),
            }
            data = {
                "model": resolved_model,
                "customName": custom_name,
                "text": reference_text,
            }
            headers = {"Authorization": f"Bearer {resolved_key}"}
            logger.info("Uploading reference voice to SiliconFlow: model=%s customName=%s", resolved_model, custom_name)
            try:
                resp = client.post(upload_url, headers=headers, data=data, files=files)
            except httpx.RequestError as exc:
                raise ClonerUpstreamError(f"无法连接硅基流动接口（{upload_url}）：{exc}") from exc

            if resp.status_code >= 400:
                detail = _extract_error_detail(resp)
                raise ClonerUpstreamError(f"硅基流动音色上传失败（HTTP {resp.status_code}）：{detail}")

            try:
                payload = resp.json()
            except ValueError as exc:
                raise ClonerUpstreamError("硅基流动音色上传返回的不是有效 JSON。") from exc

            voice_uri = payload.get("uri") if isinstance(payload, dict) else None
            if not voice_uri:
                raise ClonerUpstreamError(f"硅基流动响应缺少 uri 字段：{payload}")
        finally:
            if should_close:
                client.close()

        sample_generated = False
        if sample_output_path is not None and sample_text:
            self._synthesize_siliconflow(
                api_base=resolved_base,
                api_key=resolved_key,
                model=resolved_model,
                voice_uri=voice_uri,
                text=sample_text,
                output_path=sample_output_path,
                speed=speed,
            )
            sample_generated = True

        return {
            "status": "ready",
            "provider": "siliconflow",
            "model": resolved_model,
            "remote_voice_id": voice_uri,
            "custom_name": custom_name,
            "voice_name": name,
            "sample_generated": sample_generated,
            "api_base": resolved_base,
        }

    def _synthesize_siliconflow(
        self,
        api_base: str,
        api_key: str,
        model: str,
        voice_uri: str,
        text: str,
        output_path: Path,
        speed: float = 1.0,
    ) -> None:
        speech_url = f"{api_base.rstrip('/')}/audio/speech"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": model,
            "input": text,
            "voice": voice_uri,
            "response_format": "wav",
            "speed": max(0.5, min(2.0, float(speed))),
        }

        client, should_close = self._client(timeout=60.0, url=speech_url)
        try:
            try:
                resp = client.post(speech_url, headers=headers, json=payload)
            except httpx.RequestError as exc:
                raise ClonerUpstreamError(f"无法连接硅基流动合成接口（{speech_url}）：{exc}") from exc

            if resp.status_code >= 400:
                detail = _extract_error_detail(resp)
                raise ClonerUpstreamError(f"硅基流动试听合成失败（HTTP {resp.status_code}）：{detail}")

            if not resp.content:
                raise ClonerUpstreamError("硅基流动试听合成返回了空音频。")

            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(resp.content)
        finally:
            if should_close:
                client.close()

    # ─── FishSpeech (self-hosted api_server.py) ──────────────────

    def _clone_fishspeech(
        self,
        voice_id: str,
        audio_path: Path,
        name: str,
        reference_text: str,
        sample_text: str,
        sample_output_path: Optional[Path],
        api_key: Optional[str],
        api_base: Optional[str],
    ) -> dict[str, Any]:
        resolved_base = (api_base or os.getenv("FISHSPEECH_API_BASE", DEFAULT_FISHSPEECH_BASE)).strip().rstrip("/")
        resolved_key = (api_key or os.getenv("FISHSPEECH_API_KEY", "")).strip()
        if not reference_text:
            raise ClonerConfigError("请填写与录音内容一致的参考文本（reference_text），以便 FishSpeech 进行声学对齐。")

        target_sample = sample_output_path
        if target_sample is None:
            raise ClonerConfigError("FishSpeech 克隆需要试听输出路径。")

        self._synthesize_fishspeech(
            api_base=resolved_base,
            api_key=resolved_key,
            audio_path=audio_path,
            reference_text=reference_text,
            text=sample_text,
            output_path=target_sample,
        )

        return {
            "status": "ready",
            "provider": "fishspeech",
            "model": "fishspeech-v1.5",
            "remote_voice_id": voice_id,
            "voice_name": name,
            "sample_generated": True,
            "api_base": resolved_base,
        }

    def _synthesize_fishspeech(
        self,
        api_base: str,
        api_key: str,
        audio_path: Path,
        reference_text: str,
        text: str,
        output_path: Path,
    ) -> None:
        tts_url = f"{api_base.rstrip('/')}/v1/tts"
        audio_b64 = base64.b64encode(audio_path.read_bytes()).decode("ascii")
        payload = {
            "text": text,
            "format": "wav",
            "reference_id": None,
            "references": [
                {
                    "audio": audio_b64,
                    "text": reference_text,
                }
            ],
            "normalize": True,
            "streaming": False,
        }
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        client, should_close = self._client(timeout=120.0, url=tts_url)
        try:
            try:
                resp = client.post(tts_url, headers=headers, json=payload)
            except httpx.RequestError as exc:
                raise ClonerUpstreamError(
                    f"无法连接 FishSpeech 服务（{api_base}）。请确认已启动 tools/api_server.py，或改用硅基流动/演示预览模式。错误：{exc}"
                ) from exc

            if resp.status_code >= 400:
                detail = _extract_error_detail(resp)
                raise ClonerUpstreamError(f"FishSpeech 合成失败（HTTP {resp.status_code}）：{detail}")

            if not resp.content:
                raise ClonerUpstreamError("FishSpeech 返回了空音频。")

            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(resp.content)
        finally:
            if should_close:
                client.close()

    # ─── Explicit Demo Preview Mode ──────────────────────────────

    def _clone_mock(self, voice_id: str, name: str, model: Optional[str]) -> dict[str, Any]:
        resolved_model = (model or os.getenv("SILICONFLOW_MODEL", DEFAULT_SILICONFLOW_MODEL)).strip()
        return {
            "status": "mock",
            "provider": "mock",
            "model": resolved_model,
            "remote_voice_id": f"speech:demo-{voice_id}:mock",
            "voice_name": name,
            "sample_generated": False,
            "api_base": DEFAULT_SILICONFLOW_BASE,
            "note": "演示预览模式：未调用真实克隆接口，仅用于体验录音与配置导出流程",
        }
