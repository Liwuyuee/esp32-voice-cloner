# 集成到自建 xiaozhi-esp32-server 指南

> **前提**：本工具生成的配置用于开源自建后端 [`xinnan-tech/xiaozhi-esp32-server`](https://github.com/xinnan-tech/xiaozhi-esp32-server) 的 `data/.config.yaml`。如果设备当前连接的是官方云端（`api.tenclass.net`），不能直接导入这里的配置文件。

## 方案一：硅基流动 CosyVoice2（推荐，免 GPU）

1. 在 [硅基流动控制台](https://cloud.siliconflow.cn/account/ak) 创建 API Key。
2. 启动本工具 `python run.py`，打开 `http://127.0.0.1:8000`：
   - 录制 5–15 秒清晰人声，填写与录音一致的参考文本；
   - 选择 **硅基流动 CosyVoice2**，填入 API Key（或在 `.env` 中配置 `SILICONFLOW_API_KEY`）；
   - 点击 **开始克隆并生成试听**，在网页中先试听效果。
3. 克隆满意后，复制页面生成的 `data/.config.yaml` 片段，粘贴到 `xiaozhi-esp32-server` 的 `data/.config.yaml` 中：

```yaml
selected_module:
  TTS: CosyVoiceSiliconflow

TTS:
  CosyVoiceSiliconflow:
    type: siliconflow
    model: "FunAudioLLM/CosyVoice2-0.5B"
    voice: "speech:your_voice:xxxx:yyyy"
    output_dir: tmp/
    access_token: "你的硅基流动API密钥"
    response_format: wav
```

4. 将 `access_token` 替换为你自己的真实 API Key（本工具不会把密钥写进导出文件）。
5. 重启 `xiaozhi-esp32-server`，并把 ESP32 设备指向你的自建后端即可生效。

## 方案二：本地 FishSpeech（开源，需 GPU）

1. 在本机 GPU 环境启动 FishSpeech 的 API 服务（默认 `http://127.0.0.1:8080/v1/tts`）。
2. 在本工具中选择 **FishSpeech 本地服务**，填好地址后录音、克隆并试听。
3. 点击 **下载参考音频**，放到 `xiaozhi-esp32-server` 的 `config/assets/voice_<voice_id>_ref.wav`。
4. 将页面生成的 `FishSpeech` YAML 片段粘贴到 `data/.config.yaml`（注意 `reference_audio` 和 `reference_text` 必须与参考音频一一对应）。
5. 重启 `xiaozhi-esp32-server`。

## 录音质量建议

- 安静环境录制，麦克风距离嘴巴 15–25 cm；
- 时长建议 **5–15 秒**，语速自然清晰；
- 参考文本尽量做到**逐字准确**，标点符号也尽量一致。

## 常见问题

### 为什么我直接双击打开 `web/index.html` 无法录音？
现代浏览器在 `file://` 协议下会拦截麦克风权限 `getUserMedia`。请使用 `python run.py` 启动后端，然后访问 `http://127.0.0.1:8000`。

### 没有安装 `ffmpeg` 能用吗？
可以。本页录音按钮会直接输出标准 24 kHz 单声道 16-bit PCM WAV，无需 `ffmpeg`。只有上传 `.webm` / `.ogg` / `.flac` 等非 WAV 文件时才需要 `ffmpeg` 自动转码。
