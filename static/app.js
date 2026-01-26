// API base URL
const API_BASE = '/api';

// State
let cameras = [];
let selectedCameras = new Set();
let tasks = [];
let ws = null;

// DOM elements
const cameraListEl = document.getElementById('camera-list');
const taskListEl = document.getElementById('task-list');
const startTimeEl = document.getElementById('start-time');
const endTimeEl = document.getElementById('end-time');
const confidenceEl = document.getElementById('confidence');
const keyframeIntervalEl = document.getElementById('keyframe-interval');
const maxWorkersEl = document.getElementById('max-workers');
const maxMatchesEl = document.getElementById('max-matches');

// Initialize
document.addEventListener('DOMContentLoaded', () => {
    initializeApp();
});

async function initializeApp() {
    // Set default times (last 24 hours)
    const now = new Date();
    const yesterday = new Date(now.getTime() - 24 * 60 * 60 * 1000);

    endTimeEl.value = formatDateTimeLocal(now);
    startTimeEl.value = formatDateTimeLocal(yesterday);

    // Load cameras and tasks
    await Promise.all([loadCameras(), loadTasks()]);

    // Setup WebSocket
    setupWebSocket();

    // Setup event listeners
    setupEventListeners();
}

function formatDateTimeLocal(date) {
    const pad = n => String(n).padStart(2, '0');
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function setupEventListeners() {
    document.getElementById('btn-refresh-cameras').addEventListener('click', loadCameras);
    document.getElementById('btn-select-all').addEventListener('click', selectAllCameras);
    document.getElementById('btn-deselect-all').addEventListener('click', deselectAllCameras);
    document.getElementById('btn-start-detection').addEventListener('click', startDetection);
    document.getElementById('btn-refresh-tasks').addEventListener('click', loadTasks);
    document.getElementById('btn-delete-all').addEventListener('click', deleteAllTasks);
    document.getElementById('btn-download-all').addEventListener('click', downloadAllTasks);
}

// Camera functions
async function loadCameras() {
    cameraListEl.innerHTML = '<p class="loading">載入中...</p>';

    try {
        const response = await fetch(`${API_BASE}/cameras`);
        const data = await response.json();
        cameras = data.cameras;
        renderCameras();
    } catch (error) {
        cameraListEl.innerHTML = '<p class="empty">載入失敗</p>';
        console.error('Failed to load cameras:', error);
    }
}

function renderCameras() {
    if (cameras.length === 0) {
        cameraListEl.innerHTML = '<p class="empty">找不到任何鏡頭資料夾</p>';
        return;
    }

    cameraListEl.innerHTML = cameras.map(camera => `
        <div class="camera-item ${selectedCameras.has(camera.name) ? 'selected' : ''}"
             data-name="${camera.name}">
            <input type="checkbox" ${selectedCameras.has(camera.name) ? 'checked' : ''}>
            <div class="camera-info">
                <div class="camera-name">${camera.name}</div>
                <div class="camera-meta">
                    ${camera.file_count} 個檔案
                    ${camera.earliest_time ? `<br>${formatDateTime(camera.earliest_time)} - ${formatDateTime(camera.latest_time)}` : ''}
                </div>
            </div>
        </div>
    `).join('');

    // Add click handlers
    cameraListEl.querySelectorAll('.camera-item').forEach(item => {
        item.addEventListener('click', () => toggleCamera(item.dataset.name));
    });
}

function toggleCamera(name) {
    if (selectedCameras.has(name)) {
        selectedCameras.delete(name);
    } else {
        selectedCameras.add(name);
    }
    renderCameras();
}

function selectAllCameras() {
    cameras.forEach(c => selectedCameras.add(c.name));
    renderCameras();
}

function deselectAllCameras() {
    selectedCameras.clear();
    renderCameras();
}

// Task functions
async function loadTasks() {
    try {
        const response = await fetch(`${API_BASE}/tasks`);
        const data = await response.json();
        tasks = data.tasks;
        renderTasks();
    } catch (error) {
        console.error('Failed to load tasks:', error);
    }
}

function renderTasks() {
    if (tasks.length === 0) {
        taskListEl.innerHTML = '<p class="empty">尚無任務</p>';
        return;
    }

    taskListEl.innerHTML = tasks.map(task => `
        <div class="task-item status-${task.status}" data-id="${task.id}">
            <div class="task-info">
                <div class="task-header">
                    <span class="task-camera">${task.camera}</span>
                    <span class="task-status ${task.status}">${getStatusText(task.status)}</span>
                </div>
                ${renderTaskProgress(task)}
                ${renderTaskResult(task)}
            </div>
            <div class="task-actions">
                ${renderTaskActions(task)}
            </div>
        </div>
    `).join('');

    // Add action handlers
    taskListEl.querySelectorAll('[data-action]').forEach(btn => {
        btn.addEventListener('click', (e) => {
            e.stopPropagation();
            const action = btn.dataset.action;
            const taskId = btn.closest('.task-item').dataset.id;
            handleTaskAction(action, taskId);
        });
    });
}

function renderTaskProgress(task) {
    if (!['processing', 'merging'].includes(task.status)) return '';

    const progress = task.progress || { processed_files: 0, total_files: 0, percentage: 0 };
    return `
        <div class="task-progress">
            <div class="progress-bar">
                <div class="progress-bar-fill" style="width: ${progress.percentage}%"></div>
            </div>
            <div class="progress-text">
                ${progress.processed_files} / ${progress.total_files} 個檔案 (${progress.percentage.toFixed(1)}%)
            </div>
        </div>
    `;
}

function renderTaskResult(task) {
    if (task.status === 'done' && task.result) {
        const sizeMB = (task.result.output_size_bytes / 1024 / 1024).toFixed(2);
        return `
            <div class="task-result">
                偵測到 ${task.result.matched_files} 個檔案含有人物，輸出檔案大小: ${sizeMB} MB
            </div>
        `;
    }
    if (task.status === 'not_found') {
        return '<div class="task-result">未偵測到人物</div>';
    }
    if (task.status === 'failed' && task.error) {
        return `<div class="task-result" style="color: #ff4757;">錯誤: ${task.error}</div>`;
    }
    return '';
}

function renderTaskActions(task) {
    const actions = [];

    if (['queued', 'processing'].includes(task.status)) {
        actions.push('<button class="btn btn-danger" data-action="cancel">取消</button>');
    }

    if (task.status === 'done') {
        actions.push('<button class="btn btn-success" data-action="download">下載</button>');
    }

    if (['done', 'not_found', 'failed', 'cancelled'].includes(task.status)) {
        actions.push('<button class="btn btn-secondary" data-action="delete">刪除</button>');
    }

    return actions.join('');
}

async function handleTaskAction(action, taskId) {
    try {
        switch (action) {
            case 'cancel':
                await fetch(`${API_BASE}/tasks/${taskId}/cancel`, { method: 'POST' });
                break;
            case 'delete':
                await fetch(`${API_BASE}/tasks/${taskId}`, { method: 'DELETE' });
                break;
            case 'download':
                window.open(`${API_BASE}/tasks/${taskId}/download`, '_blank');
                return;
        }
        await loadTasks();
    } catch (error) {
        console.error(`Failed to ${action} task:`, error);
    }
}

async function startDetection() {
    if (selectedCameras.size === 0) {
        alert('請選擇至少一個鏡頭');
        return;
    }

    const startTime = startTimeEl.value;
    const endTime = endTimeEl.value;

    if (!startTime || !endTime) {
        alert('請設定時間區段');
        return;
    }

    const payload = {
        cameras: Array.from(selectedCameras),
        start_time: new Date(startTime).toISOString(),
        end_time: new Date(endTime).toISOString(),
        confidence_threshold: parseFloat(confidenceEl.value) || 0.5,
        keyframe_interval: parseInt(keyframeIntervalEl.value) || 10,
        max_workers: parseInt(maxWorkersEl.value) || 4,
        max_matches: parseInt(maxMatchesEl.value) || 0
    };

    try {
        const response = await fetch(`${API_BASE}/tasks`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });

        if (response.ok) {
            selectedCameras.clear();
            renderCameras();
            await loadTasks();
        } else {
            const error = await response.json();
            alert(`建立任務失敗: ${error.detail || '未知錯誤'}`);
        }
    } catch (error) {
        console.error('Failed to create tasks:', error);
        alert('建立任務失敗');
    }
}

async function deleteAllTasks() {
    if (tasks.length === 0) {
        alert('沒有任務可刪除');
        return;
    }

    if (!confirm(`確定要刪除所有 ${tasks.length} 個任務嗎？`)) {
        return;
    }

    try {
        const response = await fetch(`${API_BASE}/tasks`, { method: 'DELETE' });
        if (response.ok) {
            await loadTasks();
        } else {
            const error = await response.json();
            alert(`刪除失敗: ${error.detail || '未知錯誤'}`);
        }
    } catch (error) {
        console.error('Failed to delete all tasks:', error);
        alert('刪除失敗');
    }
}

async function downloadAllTasks() {
    const completedTasks = tasks.filter(t => t.status === 'done');
    if (completedTasks.length === 0) {
        alert('沒有已完成的任務可下載');
        return;
    }

    window.open(`${API_BASE}/tasks/download-all`, '_blank');
}

// WebSocket
function setupWebSocket() {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    ws = new WebSocket(`${protocol}//${window.location.host}/api/ws/tasks`);

    ws.onmessage = (event) => {
        const message = JSON.parse(event.data);
        handleWebSocketMessage(message);
    };

    ws.onclose = () => {
        // Reconnect after 3 seconds
        setTimeout(setupWebSocket, 3000);
    };

    ws.onerror = (error) => {
        console.error('WebSocket error:', error);
    };
}

function handleWebSocketMessage(message) {
    const taskIndex = tasks.findIndex(t => t.id === message.task_id);

    if (taskIndex >= 0) {
        // Update existing task
        tasks[taskIndex] = { ...tasks[taskIndex], ...message };
    } else {
        // Load fresh task list
        loadTasks();
        return;
    }

    renderTasks();
}

// Utilities
function getStatusText(status) {
    const statusMap = {
        'queued': '等待中',
        'processing': '處理中',
        'merging': '合併中',
        'done': '完成',
        'not_found': '未偵測到',
        'failed': '失敗',
        'cancelled': '已取消'
    };
    return statusMap[status] || status;
}

function formatDateTime(isoString) {
    if (!isoString) return '';
    const date = new Date(isoString);
    return date.toLocaleString('zh-TW', {
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit'
    });
}
