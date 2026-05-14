/* ESP32 Voice Cloner — 浏览器录音 + API 调用逻辑 */

const API_BASE = 'http://localhost:8000';

// DOM refs
const btnRecord = document.getElementById('btn-record');
const recordIcon = document.getElementById('record-icon');
const recordText = document.getElementById('record-text');
const timer = document.getElementById('timer');
const canvas = document.getElementById('waveform-canvas');
const audioPreview = document.getElementById('audio-preview');
const audioPlayback = document.getElementById('audio-playback');
const btnClone = document.getElementById('btn-clone');
const voiceName = document.getElementById('voice-name');
const providerSelect = document.getElementById('provider-select');
const loading = document.getElementById('loading');
const resultCard = document.getElementById('result-card');

// State
let mediaRecorder = null;
let audioChunks = [];
let audioBlob = null;
let recordingTimer = null;
let seconds = 0;
let isRecording = false;
let analyser = null;
let audioContext = null;

// ─── 录音 ──────────────────────────────────────────────

btnRecord.addEventListener('click', async () => {
    if (isRecording) {
        stopRecording();
    } else {
        await startRecording();
    }
});

async function startRecording() {
    try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: {
            sampleRate: 16000,
            channelCount: 1,
            echoCancellation: true,
            noiseSuppression: true,
        }});

        // Audio context for waveform
        audioContext = new AudioContext();
        const source = audioContext.createMediaStreamSource(stream);
        analyser = audioContext.createAnalyser();
        analyser.fftSize = 256;
        source.connect(analyser);
        drawWaveform();

        // MediaRecorder
        const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
            ? 'audio/webm;codecs=opus' : 'audio/webm';
        mediaRecorder = new MediaRecorder(stream, { mimeType });
        audioChunks = [];

        mediaRecorder.ondataavailable = e => audioChunks.push(e.data);
        mediaRecorder.onstop = () => {
            audioBlob = new Blob(audioChunks, { type: mimeType });
            const url = URL.createObjectURL(audioBlob);
            audioPlayback.src = url;
            audioPreview.style.display = 'block';
            btnClone.disabled = false;
            stream.getTracks().forEach(t => t.stop());
        };

        mediaRecorder.start();
        isRecording = true;
        btnRecord.classList.add('recording');
        recordIcon.textContent = '⏹️';
        recordText.textContent = '停止录制';
        seconds = 0;
        startTimer();

    } catch (err) {
        alert('麦克风访问被拒绝：' + err.message);
    }
}

function stopRecording() {
    if (mediaRecorder && mediaRecorder.state !== 'inactive') {
        mediaRecorder.stop();
    }
    isRecording = false;
    btnRecord.classList.remove('recording');
    recordIcon.textContent = '🎙️';
    recordText.textContent = '重新录制';
    stopTimer();
    if (audioContext) {
        audioContext.close();
    }
}

// ─── 波形 ──────────────────────────────────────────────

function drawWaveform() {
    const ctx = canvas.getContext('2d');
    const bufferLength = analyser.frequencyBinCount;
    const dataArray = new Uint8Array(bufferLength);
    const { width, height } = canvas;
    const centerY = height / 2;

    function draw() {
        if (!isRecording) return;
        requestAnimationFrame(draw);
        analyser.getByteTimeDomainData(dataArray);

        ctx.fillStyle = '#111';
        ctx.fillRect(0, 0, width, height);
        ctx.lineWidth = 2;
        ctx.strokeStyle = '#4361ee';
        ctx.beginPath();

        const sliceWidth = width / bufferLength;
        let x = 0;
        for (let i = 0; i < bufferLength; i++) {
            const v = dataArray[i] / 128.0;
            const y = centerY + (v - 1) * centerY * 0.8;
            i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
            x += sliceWidth;
        }
        ctx.stroke();
    }
    draw();
}

// ─── 计时器 ──────────────────────────────────────────────

function startTimer() {
    timer.textContent = '00:00';
    recordingTimer = setInterval(() => {
        seconds++;
        const m = String(Math.floor(seconds / 60)).padStart(2, '0');
        const s = String(seconds % 60).padStart(2, '0');
        timer.textContent = `${m}:${s}`;
        if (seconds >= 30) stopRecording();  // max 30s
    }, 1000);
}

function stopTimer() {
    clearInterval(recordingTimer);
}

// ─── 克隆 ──────────────────────────────────────────────

btnClone.addEventListener('click', async () => {
    if (!audioBlob) return;

    loading.style.display = 'block';
    btnClone.disabled = true;
    resultCard.style.display = 'none';

    const formData = new FormData();
    formData.append('file', audioBlob, 'recording.webm');
    formData.append('name', voiceName.value || 'my_voice');
    formData.append('provider', providerSelect.value);

    try {
        const res = await fetch(`${API_BASE}/clone`, { method: 'POST', body: formData });
        if (!res.ok) throw new Error(`HTTP ${res.status}: ${await res.text()}`);

        const data = await res.json();
        showResult(data);

    } catch (err) {
        // Mock fallback
        if (err.message.includes('Failed to fetch')) {
            alert('后端服务未启动。请先运行: python backend/main.py');
        } else {
            alert('克隆失败：' + err.message);
        }
    } finally {
        loading.style.display = 'none';
        btnClone.disabled = false;
    }
});

// ─── 结果展示 ──────────────────────────────────────────

function showResult(data) {
    resultCard.style.display = 'block';
    document.getElementById('result-name').textContent = `${data.name} ✅`;
    document.getElementById('result-id').textContent = data.voice_id;
    document.getElementById('result-provider').textContent = data.provider;
    document.getElementById('deploy-id').textContent = data.voice_id;

    const config = data.config || {};
    document.getElementById('config-preview').textContent =
        JSON.stringify(config, null, 2);

    const btnDownload = document.getElementById('btn-download');
    btnDownload.onclick = () => {
        const blob = new Blob([JSON.stringify(config, null, 2)], { type: 'application/json' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${data.voice_id}_profile.json`;
        a.click();
    };

    resultCard.scrollIntoView({ behavior: 'smooth' });
}

// ─── 初始化 Canvas 尺寸 ──────────────────────────────

function resizeCanvas() {
    const rect = canvas.parentElement.getBoundingClientRect();
    canvas.width = rect.width || 600;
    canvas.height = 80;
}
window.addEventListener('resize', resizeCanvas);
resizeCanvas();
