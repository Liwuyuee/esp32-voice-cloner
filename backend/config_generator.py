"""配置文件生成器 — 将克隆的声音配置转换为 xiaozhi-esp32-server 可用的格式"""

import json
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


class ConfigGenerator:
    """生成 xiaozhi-esp32-server 可用的语音配置文件"""

    def generate(
        self,
        voice_id: str,
        voice_name: str,
        clone_result: dict,
        provider: str = "cosyvoice",
    ) -> dict:
        """生成完整的语音配置文件

        Args:
            voice_id: 声音唯一标识
            voice_name: 声音名称
            clone_result: cloner.clone() 返回的结果
            provider: 克隆后端

        Returns:
            dict: xiaozhi-esp32-server 可用的配置
        """
        if provider == "cosyvoice":
            return self._generate_cosyvoice(voice_id, voice_name, clone_result)
        elif provider == "fishspeech":
            return self._generate_fishspeech(voice_id, voice_name, clone_result)
        else:
            return self._generate_generic(voice_id, voice_name, clone_result)

    def _generate_cosyvoice(
        self, voice_id: str, voice_name: str, clone_result: dict
    ) -> dict:
        """CosyVoice 配置格式"""
        return {
            "voice_profile_version": "1.0",
            "voice_id": voice_id,
            "voice_name": voice_name,
            "provider": "cosyvoice",
            "model": "cosyvoice-v1",
            "cloned": True,
            "parameters": {
                "speed": 1.0,
                "pitch": 1.0,
                "volume": 1.0,
            },
            "xiaozhi_server_config": {
                "tts_type": "cosyvoice",
                "cosyvoice_voice_id": clone_result.get("voice_id", ""),
                "description": f"Cloned voice: {voice_name}",
            },
            "notes": "Place this config in xiaozhi-esp32-server's data/voices/ directory",
        }

    def _generate_fishspeech(
        self, voice_id: str, voice_name: str, clone_result: dict
    ) -> dict:
        """FishSpeech 配置格式"""
        return {
            "voice_profile_version": "1.0",
            "voice_id": voice_id,
            "voice_name": voice_name,
            "provider": "fishspeech",
            "model": "fishspeech-v1.5",
            "cloned": True,
            "parameters": {
                "speed": 1.0,
                "pitch": 1.0,
                "volume": 1.0,
            },
            "xiaozhi_server_config": {
                "tts_type": "fishspeech",
                "fishspeech_voice_id": voice_name,
                "description": f"Cloned voice: {voice_name}",
            },
        }

    def _generate_generic(
        self, voice_id: str, voice_name: str, clone_result: dict
    ) -> dict:
        """通用配置格式"""
        return {
            "voice_profile_version": "1.0",
            "voice_id": voice_id,
            "voice_name": voice_name,
            "provider": clone_result.get("provider", "custom"),
            "cloned": True,
            "parameters": {
                "speed": 1.0,
                "pitch": 1.0,
            },
            "custom_config": clone_result,
        }
