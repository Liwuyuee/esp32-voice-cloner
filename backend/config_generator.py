"""Generate authentic xinnan-tech/xiaozhi-esp32-server YAML and profile JSON."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any


def _yaml_quote(value: str) -> str:
    """Safely double-quote a scalar string for YAML."""
    return json.dumps(value, ensure_ascii=False)


class ConfigGenerator:
    """Generate copy-paste-ready xiaozhi-esp32-server data/.config.yaml snippets."""

    def generate(
        self,
        voice_id: str,
        voice_name: str,
        clone_result: dict[str, Any],
        provider: str,
        reference_text: str = "",
        reference_filename: str = "",
    ) -> dict[str, Any]:
        provider = (provider or "siliconflow").strip().lower()
        remote_voice_id = str(clone_result.get("remote_voice_id") or voice_id)
        model = str(clone_result.get("model") or "FunAudioLLM/CosyVoice2-0.5B")
        status = str(clone_result.get("status") or "ready")
        api_base = str(clone_result.get("api_base") or "http://127.0.0.1:8080").rstrip("/")
        created_at = datetime.now(timezone.utc).isoformat()

        if provider in {"siliconflow", "mock"}:
            tts_module = "CosyVoiceSiliconflow"
            config_yaml = self._build_siliconflow_yaml(model=model, remote_voice_id=remote_voice_id)
            deploy_steps = [
                "将下方 YAML 片段粘贴到 xiaozhi-esp32-server 的 data/.config.yaml 中。",
                "将 access_token 替换为你自己的硅基流动 API Key（本工具不会把你的密钥写入导出文件）。",
                "重启 xiaozhi-esp32-server，并将 K2 固件的 OTA/后端地址指向该自建服务器即可生效。",
            ]
            if provider == "mock":
                deploy_steps.insert(
                    0,
                    "当前为演示预览模式：请先在页面填入 SILICONFLOW_API_KEY 重新克隆，拿到真实音色 URI 后再部署。",
                )
        elif provider == "fishspeech":
            tts_module = "FishSpeech"
            ref_asset_name = f"voice_{voice_id}_ref.wav"
            if reference_filename and not reference_filename.lower().endswith(".wav"):
                ref_asset_name = reference_filename
            config_yaml = self._build_fishspeech_yaml(
                ref_asset_name=ref_asset_name,
                reference_text=reference_text,
                api_base=api_base,
            )
            deploy_steps = [
                f"点击下载参考音频，放到 xiaozhi-esp32-server 的 config/assets/{ref_asset_name}。",
                "将下方 YAML 片段粘贴到 xiaozhi-esp32-server 的 data/.config.yaml 中。",
                "确认 api_url 指向你的 FishSpeech 服务（/v1/tts），如启用鉴权请填写真实 api_key。",
                "重启 xiaozhi-esp32-server，并将 K2 固件的 OTA/后端地址指向该自建服务器即可生效。",
            ]
        else:
            raise ValueError(f"Unsupported provider for config generation: {provider}")

        profile = {
            "voice_profile_version": "2.0",
            "voice_id": voice_id,
            "voice_name": voice_name,
            "provider": provider,
            "status": status,
            "model": model,
            "remote_voice_id": remote_voice_id,
            "reference_text": reference_text,
            "sample_generated": bool(clone_result.get("sample_generated")),
            "created_at": created_at,
            "xiaozhi_server": {
                "target_file": "data/.config.yaml",
                "selected_tts_module": tts_module,
                "config_yaml": config_yaml,
                "deploy_steps": deploy_steps,
            },
        }
        return {
            "profile": profile,
            "config_yaml": config_yaml,
            "tts_module": tts_module,
            "deploy_steps": deploy_steps,
            "created_at": created_at,
        }

    def _build_siliconflow_yaml(self, model: str, remote_voice_id: str) -> str:
        return (
            "selected_module:\n"
            "  TTS: CosyVoiceSiliconflow\n"
            "\n"
            "TTS:\n"
            "  CosyVoiceSiliconflow:\n"
            "    type: siliconflow\n"
            f"    model: {_yaml_quote(model)}\n"
            f"    voice: {_yaml_quote(remote_voice_id)}\n"
            "    output_dir: tmp/\n"
            '    access_token: "你的硅基流动API密钥"\n'
            "    response_format: wav\n"
        )

    def _build_fishspeech_yaml(self, ref_asset_name: str, reference_text: str, api_base: str) -> str:
        tts_url = api_base if api_base.endswith("/v1/tts") else f"{api_base}/v1/tts"
        ref_path = f"config/assets/{ref_asset_name}"
        return (
            "selected_module:\n"
            "  TTS: FishSpeech\n"
            "\n"
            "TTS:\n"
            "  FishSpeech:\n"
            "    type: fishspeech\n"
            "    output_dir: tmp/\n"
            "    response_format: wav\n"
            "    reference_id: null\n"
            "    reference_audio:\n"
            f"      - {_yaml_quote(ref_path)}\n"
            "    reference_text:\n"
            f"      - {_yaml_quote(reference_text)}\n"
            "    normalize: true\n"
            "    max_new_tokens: 1024\n"
            "    chunk_length: 200\n"
            "    top_p: 0.7\n"
            "    repetition_penalty: 1.2\n"
            "    temperature: 0.7\n"
            "    streaming: false\n"
            '    use_memory_cache: "on"\n'
            "    seed: null\n"
            "    channels: 1\n"
            "    rate: 44100\n"
            '    api_key: "你的api_key"\n'
            f"    api_url: {_yaml_quote(tts_url)}\n"
        )
