"""Audio validation and optional ffmpeg normalization helpers."""

from __future__ import annotations

import math
import shutil
import struct
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

ALLOWED_EXTENSIONS = {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".webm"}
MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MIN_DURATION_SEC = 1.5
MAX_DURATION_SEC = 45.0
MIN_RMS_PCM16 = 25.0


class AudioValidationError(ValueError):
    """Raised when uploaded audio is invalid or unsupported."""


@dataclass
class AudioInfo:
    path: Path
    format: str
    size_bytes: int
    duration_sec: Optional[float] = None
    sample_rate: Optional[int] = None
    channels: Optional[int] = None
    sample_width: Optional[int] = None
    rms: Optional[float] = None
    normalized: bool = False


def inspect_wav(path: Path) -> AudioInfo:
    """Parse WAV metadata and validate duration and energy."""
    try:
        with wave.open(str(path), "rb") as wf:
            channels = wf.getnchannels()
            sample_width = wf.getsampwidth()
            sample_rate = wf.getframerate()
            frame_count = wf.getnframes()
            frames = wf.readframes(frame_count)
    except (wave.Error, EOFError, OSError) as exc:
        raise AudioValidationError(f"WAV 文件解析失败，请确认文件未损坏：{exc}") from exc

    if channels <= 0 or sample_rate <= 0:
        raise AudioValidationError("WAV 音频参数异常（声道数或采样率无效）。")

    duration_sec = frame_count / float(sample_rate)
    if duration_sec < MIN_DURATION_SEC:
        raise AudioValidationError(
            f"录音过短（{duration_sec:.1f} 秒），请至少录制 {MIN_DURATION_SEC:.1f} 秒以上清晰人声（建议 5–15 秒）。"
        )
    if duration_sec > MAX_DURATION_SEC:
        raise AudioValidationError(
            f"录音过长（{duration_sec:.1f} 秒），请控制在 {MAX_DURATION_SEC:.0f} 秒以内（建议 5–15 秒）。"
        )

    rms: Optional[float] = None
    if sample_width == 2 and frames:
        sample_count = len(frames) // 2
        if sample_count > 0:
            # Sample at most ~200k points for fast RMS validation
            step = max(1, sample_count // 200_000)
            total_sq = 0.0
            checked = 0
            for idx in range(0, sample_count, step):
                sample = struct.unpack_from("<h", frames, idx * 2)[0]
                total_sq += float(sample * sample)
                checked += 1
            rms = math.sqrt(total_sq / checked) if checked else 0.0
            if rms < MIN_RMS_PCM16:
                raise AudioValidationError("未检测到有效声音（音量过低或静音），请检查麦克风后重录。")
    elif sample_width == 1 and frames:
        total_sq = 0.0
        for byte in frames:
            centered = byte - 128
            total_sq += float(centered * centered)
        rms = math.sqrt(total_sq / len(frames))
        if rms < 1.0:
            raise AudioValidationError("未检测到有效声音（音量过低或静音），请检查麦克风后重录。")

    return AudioInfo(
        path=path,
        format="wav",
        size_bytes=path.stat().st_size,
        duration_sec=round(duration_sec, 2),
        sample_rate=sample_rate,
        channels=channels,
        sample_width=sample_width,
        rms=round(rms, 1) if rms is not None else None,
        normalized=False,
    )


def prepare_reference_audio(
    raw_bytes: bytes,
    filename: str,
    dest_stem: Path,
    require_wav: bool = False,
) -> AudioInfo:
    """Validate uploaded reference audio and normalize to 24 kHz mono WAV when ffmpeg is available."""
    if not raw_bytes:
        raise AudioValidationError("上传的音频文件为空。")
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise AudioValidationError(f"音频文件超过大小限制（最大 {MAX_UPLOAD_BYTES // (1024 * 1024)} MB）。")

    ext = Path(filename or "recording.wav").suffix.lower() or ".wav"
    if ext not in ALLOWED_EXTENSIONS:
        allowed_text = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise AudioValidationError(f"不支持的音频格式：{ext}。支持的格式：{allowed_text}")

    dest_stem.parent.mkdir(parents=True, exist_ok=True)

    if ext == ".wav":
        wav_path = dest_stem.with_suffix(".wav")
        wav_path.write_bytes(raw_bytes)
        try:
            return inspect_wav(wav_path)
        except Exception:
            wav_path.unlink(missing_ok=True)
            raise

    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin:
        raw_path = dest_stem.with_suffix(f".src{ext}")
        wav_path = dest_stem.with_suffix(".wav")
        raw_path.write_bytes(raw_bytes)
        try:
            proc = subprocess.run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-i",
                    str(raw_path),
                    "-ac",
                    "1",
                    "-ar",
                    "24000",
                    "-sample_fmt",
                    "s16",
                    str(wav_path),
                ],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if proc.returncode != 0 or not wav_path.exists():
                wav_path.unlink(missing_ok=True)
                stderr_tail = (proc.stderr or "").strip()[-240:]
                raise AudioValidationError(f"ffmpeg 转码失败：{stderr_tail or '请改用 WAV 文件上传'}")
            info = inspect_wav(wav_path)
            info.normalized = True
            return info
        except subprocess.TimeoutExpired as exc:
            wav_path.unlink(missing_ok=True)
            raise AudioValidationError("音频转码超时，请尝试上传更短的 WAV 文件。") from exc
        finally:
            raw_path.unlink(missing_ok=True)

    if ext in {".mp3", ".m4a"} and not require_wav:
        out_path = dest_stem.with_suffix(ext)
        out_path.write_bytes(raw_bytes)
        return AudioInfo(
            path=out_path,
            format=ext.lstrip("."),
            size_bytes=len(raw_bytes),
            normalized=False,
        )

    raise AudioValidationError(
        f"当前环境未安装 ffmpeg，暂无法直接转换 {ext} 格式。"
        "请直接使用本页面的麦克风录音（自动导出标准 WAV），上传 .wav 文件，或安装 ffmpeg。"
    )
