"""Automated tests for ESP32 Voice Cloner v2."""

from __future__ import annotations

import base64
import io
import json
import math
import struct
import wave
from pathlib import Path

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

from backend.audio_utils import AudioValidationError, prepare_reference_audio
from backend.cloner import VoiceCloner, sanitize_custom_name
from backend.main import create_app


def make_wav_bytes(
    duration_sec: float = 2.5,
    sample_rate: int = 24000,
    amplitude: int = 6000,
) -> bytes:
    """Generate a valid mono 16-bit PCM WAV buffer (sine tone or silence)."""
    frame_count = int(duration_sec * sample_rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(frame_count):
            val = int(amplitude * math.sin(2.0 * math.pi * 440.0 * i / sample_rate)) if amplitude else 0
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


def test_audio_validation_accepts_valid_wav(tmp_path: Path) -> None:
    wav_bytes = make_wav_bytes(duration_sec=2.0, amplitude=5000)
    info = prepare_reference_audio(wav_bytes, "ok.wav", tmp_path / "ref")
    assert info.format == "wav"
    assert info.sample_rate == 24000
    assert info.channels == 1
    assert info.duration_sec == pytest.approx(2.0, abs=0.05)
    assert info.rms is not None and info.rms > 1000
    assert info.path.exists()


def test_audio_validation_rejects_short_wav(tmp_path: Path) -> None:
    wav_bytes = make_wav_bytes(duration_sec=0.6, amplitude=5000)
    with pytest.raises(AudioValidationError, match="过短"):
        prepare_reference_audio(wav_bytes, "short.wav", tmp_path / "ref")


def test_audio_validation_rejects_silent_wav(tmp_path: Path) -> None:
    wav_bytes = make_wav_bytes(duration_sec=2.5, amplitude=0)
    with pytest.raises(AudioValidationError, match="静音"):
        prepare_reference_audio(wav_bytes, "silent.wav", tmp_path / "ref")


def test_audio_validation_rejects_disallowed_extension(tmp_path: Path) -> None:
    with pytest.raises(AudioValidationError, match="不支持"):
        prepare_reference_audio(b"1234", "bad.exe", tmp_path / "ref")


def test_sanitize_custom_name() -> None:
    assert sanitize_custom_name("我的声音", "voice_abcd1234") == "voice_abcd1234"
    assert sanitize_custom_name("My Voice #1!", "fallback") == "My_Voice_1"
    assert len(sanitize_custom_name("a" * 50, "fallback")) == 32


def test_siliconflow_clone_and_resynthesize_and_no_key_leak(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SILICONFLOW_API_KEY", raising=False)
    sample_wav = make_wav_bytes(duration_sec=1.8, amplitude=3000)
    seen_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(request)
        assert request.headers.get("Authorization") == "Bearer sk-test-secret"
        if request.url.path.endswith("/uploads/audio/voice"):
            body_text = request.content.decode("latin1")
            assert "FunAudioLLM/CosyVoice2-0.5B" in body_text
            assert "voice_" in body_text
            return httpx.Response(200, json={"uri": "speech:voice_demo:12345:abcdef"})
        if request.url.path.endswith("/audio/speech"):
            payload = json.loads(request.content.decode("utf-8"))
            assert payload["voice"] == "speech:voice_demo:12345:abcdef"
            assert payload["response_format"] == "wav"
            return httpx.Response(200, content=sample_wav, headers={"Content-Type": "audio/wav"})
        return httpx.Response(404)

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    cloner = VoiceCloner(http_client=http_client)
    app = create_app(data_dir=tmp_path / "data", cloner=cloner)
    client = TestClient(app)

    ref_wav = make_wav_bytes(duration_sec=2.5, amplitude=5000)
    res = client.post(
        "/api/clone",
        files={"file": ("recording.wav", ref_wav, "audio/wav")},
        data={
            "name": "我的声音",
            "provider": "siliconflow",
            "reference_text": "大家好，这是参考录音。",
            "sample_text": "你好，这是克隆后的第一句话。",
            "api_key": "sk-test-secret",
        },
    )
    assert res.status_code == 200, res.text
    data = res.json()
    vid = data["voice_id"]
    assert data["status"] == "ready"
    assert data["remote_voice_id"] == "speech:voice_demo:12345:abcdef"
    assert data["sample_generated"] is True
    assert "sk-test-secret" not in data["config_yaml"]
    assert "sk-test-secret" not in json.dumps(data["config"], ensure_ascii=False)

    parsed_yaml = yaml.safe_load(data["config_yaml"])
    assert parsed_yaml["selected_module"]["TTS"] == "CosyVoiceSiliconflow"
    sf_cfg = parsed_yaml["TTS"]["CosyVoiceSiliconflow"]
    assert sf_cfg["type"] == "siliconflow"
    assert sf_cfg["voice"] == "speech:voice_demo:12345:abcdef"
    assert sf_cfg["access_token"] == "你的硅基流动API密钥"

    # Fetch sample audio & YAML download
    sample_res = client.get(f"/api/voices/{vid}/sample.wav")
    assert sample_res.status_code == 200
    assert sample_res.content == sample_wav

    yaml_res = client.get(f"/api/voices/{vid}/config.yaml")
    assert yaml_res.status_code == 200
    assert "CosyVoiceSiliconflow" in yaml_res.text

    # Re-synthesize custom text
    resynth_res = client.post(
        f"/api/voices/{vid}/synthesize",
        json={"text": "再说一句新台词。", "api_key": "sk-test-secret", "speed": 1.1},
    )
    assert resynth_res.status_code == 200, resynth_res.text
    assert resynth_res.json()["sample_text"] == "再说一句新台词。"
    assert len(seen_requests) == 3

    http_client.close()


def test_siliconflow_missing_key_returns_400_without_mock_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SILICONFLOW_API_KEY", raising=False)
    app = create_app(data_dir=tmp_path / "data")
    client = TestClient(app)

    ref_wav = make_wav_bytes(duration_sec=2.2, amplitude=5000)
    res = client.post(
        "/api/clone",
        files={"file": ("recording.wav", ref_wav, "audio/wav")},
        data={
            "name": "测试",
            "provider": "siliconflow",
            "reference_text": "你好世界",
        },
    )
    assert res.status_code == 400
    assert "SILICONFLOW_API_KEY" in res.json()["detail"]


def test_fishspeech_clone_and_resynthesize(tmp_path: Path) -> None:
    sample_wav = make_wav_bytes(duration_sec=1.9, amplitude=4000)
    captured_payloads: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/tts"
        payload = json.loads(request.content.decode("utf-8"))
        captured_payloads.append(payload)
        assert payload["format"] == "wav"
        assert len(payload["references"]) == 1
        assert base64.b64decode(payload["references"][0]["audio"]).startswith(b"RIFF")
        return httpx.Response(200, content=sample_wav, headers={"Content-Type": "audio/wav"})

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    app = create_app(data_dir=tmp_path / "data", cloner=VoiceCloner(http_client=http_client))
    client = TestClient(app)

    ref_wav = make_wav_bytes(duration_sec=2.5, amplitude=5000)
    res = client.post(
        "/api/clone",
        files={"file": ("fish.wav", ref_wav, "audio/wav")},
        data={
            "name": "鱼音色",
            "provider": "fishspeech",
            "reference_text": "我是本地 FishSpeech 参考音频。",
            "sample_text": "本地克隆试听测试。",
            "api_base": "http://127.0.0.1:9099",
        },
    )
    assert res.status_code == 200, res.text
    data = res.json()
    vid = data["voice_id"]
    parsed_yaml = yaml.safe_load(data["config_yaml"])
    assert parsed_yaml["selected_module"]["TTS"] == "FishSpeech"
    fs_cfg = parsed_yaml["TTS"]["FishSpeech"]
    assert fs_cfg["type"] == "fishspeech"
    assert fs_cfg["api_url"] == "http://127.0.0.1:9099/v1/tts"
    assert fs_cfg["reference_audio"] == [f"config/assets/voice_{vid}_ref.wav"]
    assert fs_cfg["reference_text"] == ["我是本地 FishSpeech 参考音频。"]

    ref_res = client.get(f"/api/voices/{vid}/reference.wav")
    assert ref_res.status_code == 200
    assert ref_res.content == ref_wav

    resynth = client.post(
        f"/api/voices/{vid}/synthesize",
        json={"text": "第二句本地合成", "api_base": "http://127.0.0.1:9099"},
    )
    assert resynth.status_code == 200
    assert len(captured_payloads) == 2
    assert captured_payloads[1]["text"] == "第二句本地合成"

    http_client.close()


def test_routes_mock_mode_history_delete_and_path_traversal(tmp_path: Path) -> None:
    app = create_app(data_dir=tmp_path / "data")
    client = TestClient(app)

    assert client.get("/").status_code == 200
    assert client.get("/recorder.js").status_code == 200
    assert client.get("/style.css").status_code == 200
    status = client.get("/api/status")
    assert status.status_code == 200
    assert "siliconflow_configured" in status.json()

    ref_wav = make_wav_bytes(duration_sec=2.1, amplitude=4500)
    clone_res = client.post(
        "/api/clone",
        files={"file": ("demo.wav", ref_wav, "audio/wav")},
        data={"name": "演示音色", "provider": "mock", "reference_text": "演示测试"},
    )
    assert clone_res.status_code == 200
    data = clone_res.json()
    vid = data["voice_id"]
    assert data["status"] == "mock"
    assert data["sample_generated"] is False

    # History & delete
    listed = client.get("/api/voices").json()["voices"]
    assert len(listed) == 1 and listed[0]["voice_id"] == vid
    assert client.get(f"/api/voices/{vid}").status_code == 200
    assert client.get(f"/api/voices/{vid}/profile.json").status_code == 200
    assert client.get(f"/api/voices/{vid}/sample.wav").status_code == 404

    # Path traversal rejected
    assert client.get("/api/voices/..%2F..%2Fetc/config.yaml").status_code in (400, 404)
    assert client.delete("/api/voices/bad!id").status_code == 400

    assert client.delete(f"/api/voices/{vid}").status_code == 200
    assert client.get("/api/voices").json()["voices"] == []
