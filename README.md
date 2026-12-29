<div align="center">

<h1>ESP32 Voice Cloner</h1>

<p><strong>浏览器直录标准 WAV · 真实声音克隆与在线试听 · 一键导出 <code>xiaozhi-esp32-server</code> 配置</strong></p>

<p>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/FastAPI-Backend-009688?style=flat-square" alt="FastAPI" />
  <img src="https://img.shields.io/badge/SiliconFlow-CosyVoice2-8B5CF6?style=flat-square" alt="SiliconFlow CosyVoice2" />
  <img src="https://img.shields.io/badge/FishSpeech-Local_API-F59E0B?style=flat-square" alt="FishSpeech" />
  <img src="https://img.shields.io/badge/License-MIT-64748B?style=flat-square" alt="MIT" />
</p>

</div>

---

## 核心功能

- **浏览器直录 24 kHz 单声道 16-bit WAV**：前端用 Web Audio PCM 直接封装 WAV，无需依赖 `ffmpeg` 转码，也不再录成克隆 API 常拒收的 `webm/opus`。也支持直接拖拽/上传 `.wav`、`.mp3`、`.m4a`。
- **两条真实克隆引擎 + 显式预览模式**：
  - **硅基流动 CosyVoice2（推荐，零 GPU）**：调用 `/v1/uploads/audio/voice` 直接上传本地音频获取音色 URI（无需自己搭公网图床/OSS），再调 `/v1/audio/speech` 生成试听音频。
  - **FishSpeech 本地服务（需 GPU）**：调用自部署 `tools/api_server.py` 的 `/v1/tts`，发送 base64 参考音频与对应文字完成零样本克隆与试听。
  - **演示预览模式（`mock`）**：需用户显式选择，不会在真实引擎报错或缺少 Key 时静默回退。
- **当场试听 & 换句重合成**：克隆完成后在网页第 3 步直接播放 `sample.wav`，并可输入任意新句子再次试听效果。
- **真实可用的 `xiaozhi-esp32-server` 配置导出**：直接输出与 [`xinnan-tech/xiaozhi-esp32-server`](https://github.com/xinnan-tech/xiaozhi-esp32-server) `data/.config.yaml` 字段一致的 `CosyVoiceSiliconflow` / `FishSpeech` YAML 片段，绝不把你的真实 API Key 写入导出文件。
- **FastAPI 统一托管前端**：访问 `http://127.0.0.1:8000` 即可录音、克隆、试听和管理历史记录，彻底避开 `file://` 协议拦截麦克风权限的问题。

> **关于官方云端后端的说明**：如果小智设备当前连接的是官方后端（`api.tenclass.net`），官方云端不能直接导入自建 YAML 配置；你可以先用本工具在本机完成**录音、克隆与试听**，未来切换到自建 `xiaozhi-esp32-server` 时直接复制配置即可接入。

## 快速开始

```bash
# 1. 创建虚拟环境并安装依赖
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\activate
# macOS / Linux:
# source .venv/bin/activate
pip install -r requirements.txt

# 2. （可选）配置环境变量，也可直接在网页临时填写 API Key
cp .env.example .env

# 3. 启动服务（同时托管前端与 API）
python run.py
```

浏览器打开 **`http://127.0.0.1:8000`**（API 文档位于 `http://127.0.0.1:8000/docs`）。

也可以使用 Uvicorn 启动：

```bash
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

## 运行流程

```text
浏览器直录 24 kHz WAV / 上传音频
        │
        ▼
FastAPI 后端校验时长与音量（可选 ffmpeg 规范化）
        ├── siliconflow ──→ /v1/uploads/audio/voice + /v1/audio/speech ──→ sample.wav
        ├── fishspeech  ──→ /v1/tts (base64 references + text)         ──→ sample.wav
        └── mock        ──→ 显式演示预览（不请求外部接口）
        │
        ▼
网页在线试听 / 换句重合成 / 一键复制 data/.config.yaml
```

## 主要 API

| 方法 | 路径 | 说明 |
| :--- | :--- | :--- |
| `GET` | `/api/status` | 查看硅基流动 Key、FishSpeech 地址与 ffmpeg 状态 |
| `POST` | `/api/clone` | 上传参考音频并克隆音色、生成试听与 YAML 配置（兼容旧路径 `/clone`） |
| `POST` | `/api/voices/{voice_id}/synthesize` | 使用已保存音色按新文本重新合成试听音频 |
| `GET` | `/api/voices` | 列出已保存的音色记录（兼容 `/voices`） |
| `GET` | `/api/voices/{voice_id}` | 获取音色详情、试听地址与配置 |
| `GET` | `/api/voices/{voice_id}/config.yaml` | 下载 `xiaozhi-esp32-server` YAML 片段 |
| `GET` | `/api/voices/{voice_id}/profile.json` | 下载结构化 `voice_profile.json` |
| `GET` | `/api/voices/{voice_id}/sample.wav` | 获取试听音频 WAV |
| `GET` | `/api/voices/{voice_id}/reference.wav` | 下载参考音频 |
| `DELETE` | `/api/voices/{voice_id}` | 删除音色记录及文件 |

## 目录结构

```text
esp32-voice-cloner/
├── run.py                          # 一键启动入口
├── requirements.txt
├── .env.example                    # 环境变量模板
├── backend/
│   ├── audio_utils.py              # WAV 校验与可选 ffmpeg 转码
│   ├── cloner.py                   # SiliconFlow / FishSpeech / Mock 实现
│   ├── config_generator.py         # 真实 xiaozhi-esp32-server YAML 生成器
│   └── main.py                     # FastAPI 接口与静态前端托管
├── web/
│   ├── index.html
│   ├── recorder.js                 # 24 kHz 单声道 PCM WAV 录音与试听 UI
│   └── style.css
├── docs/integration.md             # xiaozhi-esp32-server 集成指南
├── example/
│   ├── voice_profile.json
│   └── xiaozhi_config_snippet.yaml
└── tests/
    └── test_cloner_app.py          # 自动化单元与接口测试
```

## 运行测试

```bash
pip install pytest
pytest -v
```

## 集成说明

详见 [docs/integration.md](docs/integration.md)。

## License

MIT
