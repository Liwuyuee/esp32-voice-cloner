# ESP32 Voice Cloner 🎤→🤖(仍然处于开发阶段)

**给你的 ESP32 AI 伴侣换声音——录 10 秒，克隆，部署，搞定。**

一键式 AI 声音克隆工具链，专为 [xiaozhi-esp32](https://github.com/78/xiaozhi-esp32) 设计。录一段你的声音，自动克隆并生成配置文件，让你的 ESP32 用克隆的声音说话。

## 功能

- 🎙️ **浏览器录音** — 打开网页，录 10 秒
- 🧬 **AI 声音克隆** — 基于 CosyVoice / FishSpeech 克隆音色
- ⚙️ **一键配置** — 自动生成 xiaozhi-esp32-server 配置文件
- 🔌 **即插即用** — 配置放到服务器，重启即生效
- 🆓 **免费可选** — 支持 CosyVoice 免费 API 和开源 FishSpeech 自部署

## 快速开始

### 1. 启动克隆服务

```bash
pip install -r requirements.txt
python backend/main.py
```

服务默认启动在 `http://localhost:8000`

### 2. 打开录音页面

浏览器打开 `web/index.html`，点击录制按钮说 10 秒话。

### 3. 克隆声音

点击"克隆声音"，等待几秒钟，系统自动调用 CosyVoice API 生成你的音色。

### 4. 部署到 ESP32

生成的 `voice_profile.json` 放到 xiaozhi-esp32-server 的配置目录，修改 TTS 配置为 `voice_profile.json` 中指定的音色 ID，重启服务器即可。

## 架构

```
浏览器录音 ──→ FastAPI 后端 ──→ CosyVoice API / FishSpeech
                      │
                      ↓
             voice_profile.json
                      │
                      ↓
          xiaozhi-esp32-server
                      │
                      ↓
           ESP32 用克隆的声音说话
```

## 文件说明

| 文件 | 用途 |
|------|------|
| `backend/main.py` | FastAPI 服务入口 |
| `backend/cloner.py` | 声音克隆抽象层（支持 CosyVoice / FishSpeech） |
| `backend/config_generator.py` | 生成 xiaozhi-esp32-server 配置文件 |
| `web/index.html` | 浏览器录音页面 |
| `example/voice_profile.json` | 配置样例 |
| `docs/integration.md` | xiaozhi-esp32 集成指南 |

## 声音克隆选项

### 方案 A：CosyVoice（推荐，免费）
- 阿里通义实验室出品，中文效果好
- 提供免费 API 额度
- 5 秒音频即可克隆

### 方案 B：FishSpeech（开源，自由部署）
- 完全开源，可本地/自部署
- 需要 GPU（最低 4GB VRAM）
- 隐私性最佳

## License

MIT
