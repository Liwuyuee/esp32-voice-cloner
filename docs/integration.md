# 集成到 xiaozhi-esp32 的完整指南

通过本工具链克隆的声音，可以通过以下步骤集成到 xiaozhi-esp32 生态中。

## 方案一：通过 xiaozhi-esp32-server（推荐）

xiaozhi-esp32 的 TTS 由后端服务器处理。克隆的声音需要在服务器端配置。

### 步骤

1. **下载配置文件**：在 Voice Cloner Web 界面点击"下载 voice_profile.json"

2. **放到服务器目录**：
   ```bash
   cp voice_xxxx_profile.json /path/to/xiaozhi-esp32-server/data/voices/
   ```

3. **修改服务器配置**：编辑 `data/config.yaml`
   ```yaml
   tts:
     type: cosyvoice          # 使用 CosyVoice 引擎
     voice_id: cosyvoice_xxxx # 改为你克隆的声音 ID
   ```

4. **重启服务器**：
   ```bash
   sudo systemctl restart xiaozhi-server
   # 或 docker restart xiaozhi-server
   ```

5. **验证**：对 ESP32 说"你好小智"→ 问一个问题 → 应该听到克隆后的声音

### 注意事项

- 确保服务器有访问 CosyVoice API 的网络权限
- 首次使用会有一点点延迟（约1-2秒），因为要加载声学模型
- 之后会缓存，响应速度恢复正常

## 方案二：通过浏览器直接测试（无需服务器）

克隆成功后，可以在本机通过 Python 脚本直接合成语音测试：

```python
from dashscope.audio.tts import SpeechSynthesizer

result = SpeechSynthesizer.call(
    model='cosyvoice-v1',
    voice='<你的声音ID>',
    text='你好，这是用克隆的声音合成的语音。',
)

with open('output.wav', 'wb') as f:
    f.write(result.audio)
```

## 常见问题

### 克隆的声音质量不够好？

- 尽量在安静环境录制
- 录音时长建议 10-15 秒
- 说话语速自然，带一点情感变化
- 避免背景噪音

### 每次重启服务器后声音不见了？

检查 `data/voices/` 目录是否存在，配置文件的权限是否正确。

### 不想用 CosyVoice？

本工具链也支持 FishSpeech（开源，可自部署）。在 Web 界面选择 FishSpeech 即可。
