/**
 * CVAT Upload Page JavaScript
 */

// State
let selectedLogs = [];
let projects = [];

// DOM Elements
const cvatProjectSelect = document.getElementById('cvat-project');
const taskNameInput = document.getElementById('task-name');
const summaryCount = document.getElementById('summary-count');
const summaryImages = document.getElementById('summary-images');
const logList = document.getElementById('log-list');
const btnStartUpload = document.getElementById('btn-start-upload');
const formSection = document.getElementById('form-section');
const progressSection = document.getElementById('progress-section');
const progressStatus = document.getElementById('progress-status');
const progressBar = document.getElementById('progress-bar');
const progressLog = document.getElementById('progress-log');
const resultSection = document.getElementById('result-section');
const resultIcon = document.getElementById('result-icon');
const resultMessage = document.getElementById('result-message');
const resultLink = document.getElementById('result-link');

// Initialize
document.addEventListener('DOMContentLoaded', () => {
    loadSelectedLogs();
    loadCvatProjects();
    btnStartUpload.addEventListener('click', startUpload);
});

/**
 * Load selected logs from sessionStorage
 */
function loadSelectedLogs() {
    const logsJson = sessionStorage.getItem('cvatUploadLogs');
    if (!logsJson) {
        alert('沒有選擇任何項目');
        window.location.href = 'log-viewer.html';
        return;
    }

    selectedLogs = JSON.parse(logsJson);

    if (selectedLogs.length === 0) {
        alert('沒有選擇任何項目');
        window.location.href = 'log-viewer.html';
        return;
    }

    // Update summary
    summaryCount.textContent = selectedLogs.length;
    summaryImages.textContent = selectedLogs.length * 5; // 5 frames per log

    // Generate default task name
    const now = new Date();
    const dateStr = now.toISOString().slice(0, 10).replace(/-/g, '');
    const timeStr = now.toTimeString().slice(0, 5).replace(':', '');
    taskNameInput.value = `log_upload_${dateStr}_${timeStr}`;

    // Render log list
    renderLogList();
}

/**
 * Render the list of selected logs
 */
function renderLogList() {
    const html = selectedLogs.map(log => {
        const time = new Date(log.time);
        const timeStr = time.toLocaleTimeString('zh-TW');
        const typeClass = getTypeClass(log.type);

        return `
            <div class="log-list-item">
                <span class="log-time">${timeStr}</span>
                <span class="log-type ${typeClass}">${escapeHtml(log.type)}</span>
                <span class="log-camera">${escapeHtml(log.jujia_name)}</span>
            </div>
        `;
    }).join('');

    logList.innerHTML = html;
}

/**
 * Load CVAT projects from API
 */
async function loadCvatProjects() {
    try {
        const response = await fetch('/api/cvat/projects');
        if (!response.ok) {
            throw new Error(`HTTP error: ${response.status}`);
        }

        const data = await response.json();
        projects = data.projects || [];

        // Populate select
        if (projects.length === 0) {
            cvatProjectSelect.innerHTML = '<option value="">沒有可用的 Project</option>';
        } else {
            cvatProjectSelect.innerHTML = projects.map(p =>
                `<option value="${p.id}">${escapeHtml(p.name)} (${p.tasks_count} tasks)</option>`
            ).join('');
        }
    } catch (error) {
        console.error('Failed to load CVAT projects:', error);
        cvatProjectSelect.innerHTML = '<option value="">載入失敗</option>';
    }
}

/**
 * Start the upload process
 */
async function startUpload() {
    const projectId = cvatProjectSelect.value;
    const taskName = taskNameInput.value.trim();

    if (!projectId) {
        alert('請選擇 Project');
        return;
    }

    if (!taskName) {
        alert('請輸入 Task 名稱');
        return;
    }

    // Switch to progress view
    formSection.style.display = 'none';
    progressSection.classList.add('active');

    // Clear previous log
    progressLog.innerHTML = '';

    try {
        addProgressLog('開始上傳流程...');
        setProgress(5);

        // Step 1: Extract frames for each log
        addProgressLog(`準備擷取 ${selectedLogs.length} 個影片的截圖...`);

        const frameData = [];
        for (let i = 0; i < selectedLogs.length; i++) {
            const log = selectedLogs[i];
            const progress = 10 + (i / selectedLogs.length) * 60;
            setProgress(progress);
            progressStatus.textContent = `擷取截圖中 (${i + 1}/${selectedLogs.length})...`;

            try {
                addProgressLog(`擷取 ${log.jujia_name} @ ${new Date(log.time).toLocaleTimeString()}...`);

                // Call API to extract frames
                const response = await fetch('/api/cvat/extract-frames', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        jujia_name: log.jujia_name,
                        filename: log.filename,
                        timestamp: log.time
                    })
                });

                if (!response.ok) {
                    throw new Error(`Failed to extract frames for log ${log.id}`);
                }

                const data = await response.json();
                frameData.push(...data.frames);
                addProgressLog(`  -> 擷取 ${data.frames.length} 張圖片`, 'success');

            } catch (error) {
                addProgressLog(`  -> 擷取失敗: ${error.message}`, 'error');
            }
        }

        if (frameData.length === 0) {
            throw new Error('沒有成功擷取任何圖片');
        }

        // Step 2: Create CVAT task and upload
        setProgress(75);
        progressStatus.textContent = '建立 CVAT Task 並上傳圖片...';
        addProgressLog(`建立 CVAT Task: ${taskName}...`);

        const uploadResponse = await fetch('/api/cvat/create-task', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                project_id: parseInt(projectId),
                task_name: taskName,
                frames: frameData
            })
        });

        if (!uploadResponse.ok) {
            const errorData = await uploadResponse.json();
            throw new Error(errorData.detail || 'Failed to create CVAT task');
        }

        const uploadResult = await uploadResponse.json();

        setProgress(100);
        progressStatus.textContent = '上傳完成!';
        addProgressLog(`Task 建立成功! ID: ${uploadResult.task_id}`, 'success');

        // Show result
        setTimeout(() => {
            showResult(true, uploadResult);
        }, 1000);

    } catch (error) {
        console.error('Upload failed:', error);
        addProgressLog(`上傳失敗: ${error.message}`, 'error');
        progressStatus.textContent = '上傳失敗';

        setTimeout(() => {
            showResult(false, { error: error.message });
        }, 1000);
    }
}

/**
 * Set progress bar value
 */
function setProgress(percent) {
    progressBar.style.width = `${percent}%`;
}

/**
 * Add entry to progress log
 */
function addProgressLog(message, type = '') {
    const entry = document.createElement('div');
    entry.className = `log-entry ${type}`;
    entry.textContent = message;
    progressLog.appendChild(entry);
    progressLog.scrollTop = progressLog.scrollHeight;
}

/**
 * Show result section
 */
function showResult(success, data) {
    progressSection.classList.remove('active');
    resultSection.classList.add('active');

    if (success) {
        resultIcon.textContent = '✅';
        resultMessage.textContent = `成功上傳 ${data.image_count} 張圖片至 CVAT`;
        resultLink.href = data.task_url || '#';
        resultLink.textContent = '在 CVAT 中查看 Task';
        resultLink.style.display = data.task_url ? 'inline' : 'none';

        // Clear session storage
        sessionStorage.removeItem('cvatUploadLogs');
    } else {
        resultIcon.textContent = '❌';
        resultMessage.textContent = `上傳失敗: ${data.error}`;
        resultLink.style.display = 'none';
    }
}

/**
 * Get CSS class for log type
 */
function getTypeClass(type) {
    if (!type) return '';
    const typeLower = type.toLowerCase();
    if (typeLower.includes('vest') || typeLower.includes('背心')) {
        return 'no-safety-vest';
    }
    if (typeLower.includes('helmet') || typeLower.includes('安全帽')) {
        return 'no-helmet';
    }
    return '';
}

/**
 * Escape HTML special characters
 */
function escapeHtml(text) {
    if (!text) return '';
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}
