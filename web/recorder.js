/* ESP32 Voice Cloner — native 24 kHz PCM WAV recorder, file uploader & API client */

const API_BASE = window.location.protocol === 'file:' ? 'http://127.0.0.1:8000' : '';
const TARGET_SAMPLE_RATE = 24000;
const MAX_RECORD_SECONDS = 30;

// DOM refs
const btnRecord = document.getElementById('btn-record');
const recordIcon = document.getElementById('record-icon');
const recordText = document.getElementById('record-text');
const fileUpload = document.getElementById('file-upload');
const dropZone = document.getElementById('drop-zone');
const timer = document.getElementById('timer');
const canvas = document.getElementById('waveform-canvas');
const audioMeta = document.getElementById('audio-meta');
const audioPreview = document.getElementById('audio-preview');
const audioPlayback = document.getElementById('audio-playback');
const referenceTextInput = document.getElementById('reference-text');
const voiceNameInput = document.getElementById('voice-name');
const providerSelect = document.getElementById('provider-select');
const sfApiKeyInput = document.getElementById('sf-api-key');
const fsApiBaseInput = document.getElementById('fs-api-base');
const fsApiKeyInput = document.getElementById('fs-api-key');
const sampleTextInput = document.getElementById('sample-text');
const btnClone = document.getElementById('btn-clone');
const errorBox = document.getElementById('error-box');
const loading = document.getElementById('loading');
const loadingText = document.getElementById('loading-text');
const resultPlaceholder = document.getElementById('result-placeholder');
const resultCard = document.getElementById('result-card');
const samplePlayback = document.getElementById('sample-playback');
const auditionHint = document.getElementById('audition-hint');
const resynthRow = document.getElementById('resynth-row');
const resynthText = document.getElementById('resynth-text');
const btnResynth = document.getElementById('btn-resynth');
const tabYaml = document.getElementById('tab-yaml');
const tabJson = document.getElementById('tab-json');
const configPreview = document.getElementById('config-preview');
const btnCopy = document.getElementById('btn-copy');
const btnDownloadYaml = document.getElementById('btn-download-yaml');
const btnDownloadJson = document.getElementById('btn-download-json');
const btnDownloadRef = document.getElementById('btn-download-ref');
const deployStepsEl = document.getElementById('deploy-steps');
const historyList = document.getElementById('history-list');

// State
let currentFile = null;
let currentVoice = null;
let activeTab = 'yaml';
let isRecording = false;
let audioContext = null;
let mediaStream = null;
let processorNode = null;
let analyserNode = null;
let pcmChunks = [];
let recordSampleRate = 48000;
let recordingTimer = null;
let recordSeconds = 0;

// ─── Status & Provider Panels ────────────────────────────

function updateProviderPanels() {
    const provider = providerSelect.value;
    document.getElementById('panel-siliconflow').style.display = provider === 'siliconflow' ? 'block' : 'none';
    document.getElementById('panel-fishspeech').style.display = provider === 'fishspeech' ? 'block' : 'none';
    document.getElementById('panel-mock').style.display = provider === 'mock' ? 'block' : 'none';
}
providerSelect.addEventListener('change', updateProviderPanels);

async function loadStatus() {
    try {
        const res = await fetch(`${API_BASE}/api/status`);
        if (!res.ok) return;
        const data = await res.json();

        const pillSf = document.getElementById('pill-sf');
        pillSf.textContent = data.siliconflow_configured ? '硅基流动: 已配置 Key' : '硅基流动: 待填写 Key';
        pillSf.className = `status-pill ${data.siliconflow_configured ? 'ok' : 'warn'}`;

        const pillFs = document.getElementById('pill-fs');
        pillFs.textContent = `FishSpeech: ${data.fishspeech_api_base}`;
        pillFs.className = 'status-pill neutral';
        if (data.fishspeech_api_base && !fsApiBaseInput.dataset.touched) {
            fsApiBaseInput.value = data.fishspeech_api_base;
        }

        const pillFfmpeg = document.getElementById('pill-ffmpeg');
        pillFfmpeg.textContent = data.ffmpeg_available ? 'ffmpeg: 已就绪' : 'ffmpeg: 未安装（录音直出 WAV 不受影响）';
        pillFfmpeg.className = `status-pill ${data.ffmpeg_available ? 'ok' : 'neutral'}`;
    } catch {
        // Backend might still be starting up
    }
}

fsApiBaseInput.addEventListener('input', () => {
    fsApiBaseInput.dataset.touched = '1';
});

// ─── Error helper ────────────────────────────────────────

function showError(msg) {
    if (!msg) {
        errorBox.style.display = 'none';
        errorBox.textContent = '';
        return;
    }
    errorBox.textContent = msg;
    errorBox.style.display = 'block';
}

// ─── WAV Encoding ────────────────────────────────────────

function downsampleBuffer(samples, inputRate, targetRate) {
    if (inputRate === targetRate) return samples;
    const ratio = inputRate / targetRate;
    const outputLength = Math.floor(samples.length / ratio);
    const result = new Float32Array(outputLength);
    let offsetResult = 0;
    let offsetBuffer = 0;
    while (offsetResult < outputLength) {
        const nextOffsetBuffer = Math.round((offsetResult + 1) * ratio);
        let accum = 0;
        let count = 0;
        for (let i = offsetBuffer; i < nextOffsetBuffer && i < samples.length; i++) {
            accum += samples[i];
            count++;
        }
        result[offsetResult] = count > 0 ? accum / count : 0;
        offsetResult++;
        offsetBuffer = nextOffsetBuffer;
    }
    return result;
}

function encodeWavPcm16(floatChunks, inputRate, targetRate) {
    let totalLength = 0;
    for (const c of floatChunks) totalLength += c.length;
    const merged = new Float32Array(totalLength);
    let offset = 0;
    for (const c of floatChunks) {
        merged.set(c, offset);
        offset += c.length;
    }
    const samples = downsampleBuffer(merged, inputRate, targetRate);
    const buffer = new ArrayBuffer(44 + samples.length * 2);
    const view = new DataView(buffer);

    const writeStr = (pos, s) => {
        for (let i = 0; i < s.length; i++) view.setUint8(pos + i, s.charCodeAt(i));
    };

    writeStr(0, 'RIFF');
    view.setUint32(4, 36 + samples.length * 2, true);
    writeStr(8, 'WAVE');
    writeStr(12, 'fmt ');
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true); // PCM
    view.setUint16(22, 1, true); // Mono
    view.setUint32(24, targetRate, true);
    view.setUint32(28, targetRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeStr(36, 'data');
    view.setUint32(40, samples.length * 2, true);

    let bytePos = 44;
    for (let i = 0; i < samples.length; i++) {
        const s = Math.max(-1, Math.min(1, samples[i]));
        view.setInt16(bytePos, s < 0 ? s * 0x8000 : s * 0x7fff, true);
        bytePos += 2;
    }
    return new Blob([buffer], { type: 'audio/wav' });
}

function setSelectedAudio(file, label) {
    currentFile = file;
    const url = URL.createObjectURL(file);
    audioPlayback.src = url;
    audioPreview.style.display = 'block';
    const sizeKb = (file.size / 1024).toFixed(1);
    audioMeta.textContent = `已选择：${label}（${sizeKb} KB）`;
    audioMeta.style.display = 'block';
    btnClone.disabled = false;
    showError('');
}

// ─── Recording ───────────────────────────────────────────

btnRecord.addEventListener('click', async () => {
    if (isRecording) {
        stopRecording();
    } else {
        await startRecording();
    }
});

async function startRecording() {
    showError('');
    try {
        mediaStream = await navigator.mediaDevices.getUserMedia({
            audio: {
                channelCount: 1,
                echoCancellation: true,
                noiseSuppression: true,
                autoGainControl: true,
            },
        });

        audioContext = new (window.AudioContext || window.webkitAudioContext)();
        recordSampleRate = audioContext.sampleRate;
        const source = audioContext.createMediaStreamSource(mediaStream);
        analyserNode = audioContext.createAnalyser();
        analyserNode.fftSize = 256;

        pcmChunks = [];
        processorNode = audioContext.createScriptProcessor(4096, 1, 1);
        processorNode.onaudioprocess = (event) => {
            if (!isRecording) return;
            const channelData = event.inputBuffer.getChannelData(0);
            pcmChunks.push(new Float32Array(channelData));
        };

        source.connect(analyserNode);
        analyserNode.connect(processorNode);
        processorNode.connect(audioContext.destination);

        isRecording = true;
        btnRecord.classList.add('recording');
        recordIcon.textContent = '⏹️';
        recordText.textContent = '停止录制';
        recordSeconds = 0;
        startTimer();
        drawWaveform();
    } catch (err) {
        showError(`麦克风访问失败：${err.message}。请确认通过 http://127.0.0.1:8000 打开页面并允许麦克风权限。`);
    }
}

function stopRecording() {
    if (!isRecording) return;
    isRecording = false;
    stopTimer();
    btnRecord.classList.remove('recording');
    recordIcon.textContent = '🎙️';
    recordText.textContent = '重新录制';

    if (processorNode) {
        processorNode.disconnect();
        processorNode = null;
    }
    if (mediaStream) {
        mediaStream.getTracks().forEach((t) => t.stop());
        mediaStream = null;
    }
    if (audioContext) {
        audioContext.close().catch(() => {});
        audioContext = null;
    }

    if (pcmChunks.length === 0) {
        showError('未捕获到音频数据，请重试。');
        return;
    }

    const wavBlob = encodeWavPcm16(pcmChunks, recordSampleRate, TARGET_SAMPLE_RATE);
    const wavFile = new File([wavBlob], 'recording.wav', { type: 'audio/wav' });
    setSelectedAudio(wavFile, `浏览器直录 WAV · ${TARGET_SAMPLE_RATE} Hz 单声道 · ${recordSeconds}s`);
    if (recordSeconds < 3) {
        showError('提示：录音少于 3 秒可能影响克隆效果，建议录制 5–15 秒清晰人声。');
    }
}

// ─── File Upload / Drag & Drop ───────────────────────────

fileUpload.addEventListener('change', (e) => {
    const file = e.target.files && e.target.files[0];
    if (file) {
        setSelectedAudio(file, file.name);
    }
});

dropZone.addEventListener('dragover', (e) => {
    e.preventDefault();
    dropZone.classList.add('dragover');
});
dropZone.addEventListener('dragleave', () => dropZone.classList.remove('dragover'));
dropZone.addEventListener('drop', (e) => {
    e.preventDefault();
    dropZone.classList.remove('dragover');
    const file = e.dataTransfer.files && e.dataTransfer.files[0];
    if (file) {
        setSelectedAudio(file, file.name);
    }
});

// ─── Waveform & Timer ────────────────────────────────────

function drawWaveform() {
    const ctx = canvas.getContext('2d');
    const { width, height } = canvas;
    const centerY = height / 2;
    const bufferLength = analyserNode ? analyserNode.frequencyBinCount : 128;
    const dataArray = new Uint8Array(bufferLength);

    function frame() {
        if (!isRecording || !analyserNode) return;
        requestAnimationFrame(frame);
        analyserNode.getByteTimeDomainData(dataArray);
        ctx.fillStyle = '#0c0d16';
        ctx.fillRect(0, 0, width, height);
        ctx.lineWidth = 2;
        ctx.strokeStyle = '#60a5fa';
        ctx.beginPath();
        const sliceWidth = width / bufferLength;
        let x = 0;
        for (let i = 0; i < bufferLength; i++) {
            const v = dataArray[i] / 128.0;
            const y = centerY + (v - 1) * centerY * 0.85;
            if (i === 0) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
            x += sliceWidth;
        }
        ctx.stroke();
    }
    frame();
}

function startTimer() {
    timer.textContent = '00:00';
    recordingTimer = setInterval(() => {
        recordSeconds++;
        const m = String(Math.floor(recordSeconds / 60)).padStart(2, '0');
        const s = String(recordSeconds % 60).padStart(2, '0');
        timer.textContent = `${m}:${s}`;
        if (recordSeconds >= MAX_RECORD_SECONDS) stopRecording();
    }, 1000);
}

function stopTimer() {
    clearInterval(recordingTimer);
}

// ─── Clone Request ───────────────────────────────────────

btnClone.addEventListener('click', async () => {
    if (!currentFile) return;
    showError('');

    const provider = providerSelect.value;
    const formData = new FormData();
    formData.append('file', currentFile, currentFile.name);
    formData.append('name', voiceNameInput.value.trim() || '我的声音');
    formData.append('provider', provider);
    formData.append('reference_text', referenceTextInput.value.trim());
    formData.append('sample_text', sampleTextInput.value.trim());

    if (provider === 'siliconflow' && sfApiKeyInput.value.trim()) {
        formData.append('api_key', sfApiKeyInput.value.trim());
    } else if (provider === 'fishspeech') {
        if (fsApiBaseInput.value.trim()) formData.append('api_base', fsApiBaseInput.value.trim());
        if (fsApiKeyInput.value.trim()) formData.append('api_key', fsApiKeyInput.value.trim());
    }

    loading.style.display = 'block';
    loadingText.textContent = provider === 'mock'
        ? '正在校验音频并生成预览配置...'
        : '正在上传参考音频、克隆音色并合成试听...';
    btnClone.disabled = true;

    try {
        const res = await fetch(`${API_BASE}/api/clone`, { method: 'POST', body: formData });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
            throw new Error(data.detail || `HTTP ${res.status}`);
        }
        renderVoiceResult(data, true);
        await loadHistory();
    } catch (err) {
        showError(`克隆失败：${err.message}`);
    } finally {
        loading.style.display = 'none';
        btnClone.disabled = !currentFile;
    }
});

// ─── Result & Audition ───────────────────────────────────

function renderConfigTab() {
    if (!currentVoice) return;
    if (activeTab === 'yaml') {
        tabYaml.classList.add('active');
        tabJson.classList.remove('active');
        configPreview.textContent = currentVoice.config_yaml || '';
    } else {
        tabJson.classList.add('active');
        tabYaml.classList.remove('active');
        configPreview.textContent = JSON.stringify(currentVoice.config || {}, null, 2);
    }
}

tabYaml.addEventListener('click', () => {
    activeTab = 'yaml';
    renderConfigTab();
});
tabJson.addEventListener('click', () => {
    activeTab = 'json';
    renderConfigTab();
});

function renderVoiceResult(data, shouldScroll) {
    currentVoice = data;
    resultPlaceholder.style.display = 'none';
    resultCard.style.display = 'block';

    document.getElementById('result-name').textContent = data.name || data.voice_id;
    document.getElementById('result-id').textContent = data.voice_id;
    document.getElementById('result-provider').textContent = data.provider;

    const statusBadge = document.getElementById('result-status-badge');
    if (data.status === 'mock' || data.provider === 'mock') {
        statusBadge.textContent = '🧪 演示预览模式';
        statusBadge.className = 'badge badge-warn';
    } else {
        statusBadge.textContent = '✅ 真实克隆成功';
        statusBadge.className = 'badge badge-ok';
    }

    if (data.sample_url) {
        samplePlayback.src = `${API_BASE}${data.sample_url}?t=${Date.now()}`;
        samplePlayback.style.display = 'block';
        auditionHint.textContent = `当前试听：「${data.sample_text || ''}」`;
    } else {
        samplePlayback.style.display = 'none';
        samplePlayback.removeAttribute('src');
        auditionHint.textContent = data.note || '当前音色暂无试听音频。';
    }

    if (data.provider === 'mock') {
        resynthRow.style.display = 'none';
    } else {
        resynthRow.style.display = 'flex';
        resynthText.value = data.sample_text || '';
    }

    if (data.reference_url) {
        btnDownloadRef.href = `${API_BASE}${data.reference_url}`;
        btnDownloadRef.style.display = 'inline-flex';
    } else {
        btnDownloadRef.style.display = 'none';
    }

    deployStepsEl.innerHTML = '';
    (data.deploy_steps || []).forEach((step) => {
        const li = document.createElement('li');
        li.textContent = step;
        deployStepsEl.appendChild(li);
    });

    activeTab = 'yaml';
    renderConfigTab();

    if (shouldScroll) {
        resultCard.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
}

btnResynth.addEventListener('click', async () => {
    if (!currentVoice) return;
    const text = resynthText.value.trim();
    if (!text) {
        showError('请输入要试听的句子。');
        return;
    }
    showError('');
    btnResynth.disabled = true;
    btnResynth.textContent = '合成中...';

    const payload = { text };
    if (currentVoice.provider === 'siliconflow' && sfApiKeyInput.value.trim()) {
        payload.api_key = sfApiKeyInput.value.trim();
    } else if (currentVoice.provider === 'fishspeech') {
        if (fsApiBaseInput.value.trim()) payload.api_base = fsApiBaseInput.value.trim();
        if (fsApiKeyInput.value.trim()) payload.api_key = fsApiKeyInput.value.trim();
    }

    try {
        const res = await fetch(`${API_BASE}/api/voices/${currentVoice.voice_id}/synthesize`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);

        currentVoice.sample_url = data.sample_url;
        currentVoice.sample_text = data.sample_text;
        samplePlayback.src = `${API_BASE}${data.sample_url}?t=${Date.now()}`;
        samplePlayback.style.display = 'block';
        auditionHint.textContent = `当前试听：「${data.sample_text}」`;
        samplePlayback.play().catch(() => {});
    } catch (err) {
        showError(`重新合成失败：${err.message}`);
    } finally {
        btnResynth.disabled = false;
        btnResynth.textContent = '换一句试听';
    }
});

btnCopy.addEventListener('click', async () => {
    if (!currentVoice) return;
    const text = activeTab === 'yaml'
        ? currentVoice.config_yaml
        : JSON.stringify(currentVoice.config || {}, null, 2);
    try {
        await navigator.clipboard.writeText(text);
        btnCopy.textContent = '已复制';
        setTimeout(() => { btnCopy.textContent = '复制当前配置'; }, 1500);
    } catch {
        showError('浏览器不允许自动复制，请手动选中复制。');
    }
});

btnDownloadYaml.addEventListener('click', () => {
    if (!currentVoice) return;
    window.location.href = `${API_BASE}${currentVoice.download_yaml_url}`;
});

btnDownloadJson.addEventListener('click', () => {
    if (!currentVoice) return;
    window.location.href = `${API_BASE}${currentVoice.download_json_url}`;
});

// ─── History ─────────────────────────────────────────────

async function loadHistory() {
    try {
        const res = await fetch(`${API_BASE}/api/voices`);
        if (!res.ok) return;
        const data = await res.json();
        const voices = data.voices || [];
        if (voices.length === 0) {
            historyList.innerHTML = '<p class="field-hint">暂无记录</p>';
            return;
        }
        historyList.innerHTML = '';
        voices.forEach((v) => {
            const row = document.createElement('div');
            row.className = 'history-item';

            const info = document.createElement('div');
            info.className = 'history-info';
            const title = document.createElement('strong');
            title.textContent = `${v.name || v.voice_id} `;
            const meta = document.createElement('span');
            meta.className = 'history-meta';
            meta.textContent = `${v.provider} · ${v.status === 'mock' ? '预览' : '已克隆'} · ${v.voice_id}`;
            info.appendChild(title);
            info.appendChild(meta);

            const actions = document.createElement('div');
            actions.className = 'history-actions';
            const btnLoad = document.createElement('button');
            btnLoad.className = 'btn btn-secondary btn-xs';
            btnLoad.textContent = '查看';
            btnLoad.onclick = async () => {
                const detailRes = await fetch(`${API_BASE}/api/voices/${v.voice_id}`);
                if (detailRes.ok) {
                    renderVoiceResult(await detailRes.json(), true);
                }
            };
            const btnDel = document.createElement('button');
            btnDel.className = 'btn btn-danger btn-xs';
            btnDel.textContent = '删除';
            btnDel.onclick = async () => {
                const delRes = await fetch(`${API_BASE}/api/voices/${v.voice_id}`, { method: 'DELETE' });
                if (delRes.ok) {
                    if (currentVoice && currentVoice.voice_id === v.voice_id) {
                        currentVoice = null;
                        resultCard.style.display = 'none';
                        resultPlaceholder.style.display = 'block';
                    }
                    await loadHistory();
                }
            };
            actions.appendChild(btnLoad);
            actions.appendChild(btnDel);

            row.appendChild(info);
            row.appendChild(actions);
            historyList.appendChild(row);
        });
    } catch {
        // Ignore transient network errors
    }
}

// ─── Init ────────────────────────────────────────────────

function resizeCanvas() {
    const rect = canvas.parentElement.getBoundingClientRect();
    canvas.width = rect.width || 640;
    canvas.height = 84;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#0c0d16';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
}
window.addEventListener('resize', resizeCanvas);
resizeCanvas();
updateProviderPanels();
loadStatus();
loadHistory();
