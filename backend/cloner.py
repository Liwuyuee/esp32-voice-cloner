"""Voice Cloner — 声音克隆抽象层

支持 CosyVoice（阿里通义）和 FishSpeech（开源）两种后端。
可根据 API KEY 自动选择可用方案。"""

import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


class VoiceCloner:
    """声音克隆器 — 统一接口，支持多种后端"""

    def __init__(self):
        self.cosyvoice_api_key = os.getenv("COSYVOICE_API_KEY", "")
        self.cosyvoice_app_id = os.getenv("COSYVOICE_APP_ID", "")

    def clone(
        self,
        audio_path: Path,
        name: str = "my_voice",
        provider: str = "cosyvoice",
        text: str = "你好，我是你的AI语音助手，很高兴认识你。",
    ) -> dict:
        """克隆声音

        Args:
            audio_path: 录音文件路径（支持 wav/mp3/m4a）
            name: 声音名称
            provider: 克隆后端（cosyvoice / fishspeech）
            text: 用于合成试听的文本

        Returns:
            dict: 包含 voice_id / voice_name / provider 等信息的字典
        """
        logger.info(f"Cloning voice with provider={provider}, name={name}")

        if provider == "cosyvoice":
            return self._clone_cosyvoice(audio_path, name, text)
        elif provider == "fishspeech":
            return self._clone_fishspeech(audio_path, name, text)
        else:
            raise ValueError(f"Unknown provider: {provider}")

    # ─── CosyVoice ────────────────────────────────────────────────

    def _clone_cosyvoice(
        self, audio_path: Path, name: str, text: str
    ) -> dict:
        """通过 CosyVoice API 克隆声音

        CosyVoice 是阿里通义实验室的语音克隆模型。
        API 文档：https://help.aliyun.com/document_detail/2712195.html
        """
        if not self.cosyvoice_api_key:
            logger.warning("COSYVOICE_API_KEY not set, returning mock result")
            return self._mock_result(name, "cosyvoice")

        # TODO: 实际调用 CosyVoice API
        # from dashscope.audio.tts import VoiceEnrollment, SpeechSynthesizer
        #
        # # 1. 注册声音
        # enrollment = VoiceEnrollment.call(
        #     model='cosyvoice-clone-v1',
        #     voice_prefix=name,
        #     audio_files=[str(audio_path)],
        #     api_key=self.cosyvoice_api_key,
        # )
        # voice_id = enrollment.output.voice_id
        #
        # # 2. 合成试听
        # synthesizer = SpeechSynthesizer.call(
        #     model='cosyvoice-v1',
        #     voice=voice_id,
        #     text=text,
        # )
        #

        logger.info("CosyVoice cloning simulated — "
                     "set COSYVOICE_API_KEY for real API calls")
        return self._mock_result(name, "cosyvoice")

    # ─── FishSpeech ────────────────────────────────────────────────

    def _clone_fishspeech(
        self, audio_path: Path, name: str, text: str
    ) -> dict:
        """通过 FishSpeech API 克隆声音

        FishSpeech 是开源语音合成模型。
        需要自部署 FishSpeech 服务。
        GitHub: https://github.com/fishaudio/fish-speech
        """
        api_base = os.getenv("FISHSPEECH_API_BASE", "http://localhost:8080")

        # 实际调用使用的是 FishSpeech 的 HTTP API:
        # POST {api_base}/v1/voices/register  — 注册声音
        # POST {api_base}/v1/tts             — 合成语音

        logger.info("FishSpeech cloning requires self-hosted server at %s", api_base)
        return self._mock_result(name, "fishspeech")

    # ─── Mock（API KEY 未配置时的模拟模式） ───────────────────────

    def _mock_result(self, name: str, provider: str) -> dict:
        """生成模拟结果，用于演示前端流程"""
        return {
            "voice_name": name,
            "voice_id": f"{provider}_{name.lower().replace(' ', '_')}",
            "provider": provider,
            "model": f"{provider}-clone-v1",
            "status": "mock",
            "note": "Set API KEY for real voice cloning",
        }


def check_api_key() -> dict:
    """检查可用的克隆后端"""
    available = []
    if os.getenv("COSYVOICE_API_KEY"):
        available.append("cosyvoice")
    if os.getenv("FISHSPEECH_API_BASE"):
        available.append("fishspeech")

    return {
        "available_providers": available or ["mock"],
        "cosyvoice_configured": bool(os.getenv("COSYVOICE_API_KEY")),
        "fishspeech_configured": bool(os.getenv("FISHSPEECH_API_BASE")),
        "message": "No API keys found. Using mock mode — "
                   "set COSYVOICE_API_KEY or FISHSPEECH_API_BASE for real cloning.",
    }
