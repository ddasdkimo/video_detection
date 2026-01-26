/**
 * CVAT Batch Upload Page JavaScript
 */

// State
let selectedLogs = [];
let categories = [];
let projects = [];
let suggestedMin = 5;
let suggestedMax = 50;

// DOM Elements
const cvatProjectSelect = document.getElementById('cvat-project');
const taskPrefixInput = document.getElementById('task-prefix');
const minImagesInput = document.getElementById('min-images');
const maxImagesInput = document.getElementById('max-images');
const suggestedMinEl = document.getElementById('suggested-min');
const suggestedMaxEl = document.getElementById('suggested-max');
const summaryCategories = document.getElementById('summary-categories');
const summaryTasks = document.getElementById('summary-tasks');
const summaryImages = document.getElementById('summary-images');
const categoryList = document.getElementById('category-list');
const btnStartUpload = document.getElementById('btn-start-upload');
const formSection = document.getElementById('form-section');
const progressSection = document.getElementById('progress-section');
const progressStatus = document.getElementById('progress-status');
const progressBar = document.getElementById('progress-bar');
const progressLog = document.getElementById('progress-log');
const resultSection = document.getElementById('result-section');
const resultIcon = document.getElementById('result-icon');
const resultMessage = document.getElementById('result-message');
const resultTasks = document.getElementById('result-tasks');

// Initialize
document.addEventListener('DOMContentLoaded', () => {
    loadSelectedLogs();
    loadCvatProjects();

    // Event listeners
    btnStartUpload.addEventListener('click', startUpload);
    minImagesInput.addEventListener('change', updateCategoryList);
    maxImagesInput.addEventListener('change', updateCategoryList);

    // Suggested value click handlers
    suggestedMinEl.addEventListener('click', () => {
        minImagesInput.value = suggestedMin;
        updateCategoryList();
    });
    suggestedMaxEl.addEventListener('click', () => {
        maxImagesInput.value = suggestedMax;
        updateCategoryList();
    });
});

/**
 * Load selected logs from sessionStorage
 */
function loadSelectedLogs() {
    const logsJson = sessionStorage.getItem('cvatBatchUploadLogs');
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

    // Generate default task prefix
    const now = new Date();
    const dateStr = now.toISOString().slice(0, 10).replace(/-/g, '');
    taskPrefixInput.value = `batch_${dateStr}_`;

    // Analyze categories
    analyzeCategories();
}

/**
 * Analyze selected logs into categories
 */
async function analyzeCategories() {
    try {
        const response = await fetch('/api/cvat/analyze-categories', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ logs: selectedLogs })
        });

        if (!response.ok) {
            throw new Error(`HTTP error: ${response.status}`);
        }

        const data = await response.json();
        categories = data.categories || [];
        suggestedMin = data.suggested_min || 5;
        suggestedMax = data.suggested_max || 50;

        // Update suggested values display
        suggestedMinEl.textContent = `建議: ${suggestedMin}`;
        suggestedMaxEl.textContent = `建議: ${suggestedMax}`;

        // Set default values
        minImagesInput.value = suggestedMin;
        maxImagesInput.value = suggestedMax;

        // Render category list
        updateCategoryList();

    } catch (error) {
        console.error('Failed to analyze categories:', error);
        categoryList.innerHTML = `
            <div style="padding: 40px; text-align: center; color: #dc3545;">
                分析失敗: ${escapeHtml(error.message)}
            </div>
        `;
    }
}

/**
 * Update category list based on min/max settings
 */
function updateCategoryList() {
    const minImages = parseInt(minImagesInput.value) || 5;
    const maxImages = parseInt(maxImagesInput.value) || 50;

    let totalTasks = 0;
    let totalImages = 0;

    const html = categories.map(cat => {
        const isExcluded = cat.image_count < minImages;
        const isOverLimit = cat.image_count > maxImages;
        const adjustedCount = isOverLimit ? maxImages : cat.image_count;

        let statusBadge = '';
        let statusClass = '';

        if (isExcluded) {
            statusBadge = '<span class="status-badge excluded">不上傳</span>';
            statusClass = 'excluded';
        } else if (isOverLimit) {
            statusBadge = '<span class="status-badge sampled">抽樣</span>';
            statusClass = 'over-limit';
            totalTasks++;
            totalImages += adjustedCount;
        } else {
            statusBadge = '<span class="status-badge ok">完整</span>';
            totalTasks++;
            totalImages += adjustedCount;
        }

        const typeClass = getTypeClass(cat.type);

        return `
            <div class="category-item ${statusClass}" data-key="${escapeHtml(cat.category_key)}">
                <div class="category-checkbox">
                    <input type="checkbox"
                           data-key="${escapeHtml(cat.category_key)}"
                           ${isExcluded ? 'disabled' : 'checked'}>
                </div>
                <div class="category-info">
                    <div class="category-name">${escapeHtml(cat.jujia_name)}</div>
                    <span class="category-type ${typeClass}">${escapeHtml(cat.type)}</span>
                </div>
                <div class="category-stats">
                    <div class="category-logs">
                        <div class="value">${cat.log_count}</div>
                        <div class="label">筆 Log</div>
                    </div>
                    <div class="category-images">
                        <div class="value">${cat.image_count}</div>
                        <div class="label">張圖片</div>
                        ${isOverLimit ? `<div class="adjusted">→ ${adjustedCount}</div>` : ''}
                    </div>
                </div>
                <div class="category-status">
                    ${statusBadge}
                </div>
            </div>
        `;
    }).join('');

    categoryList.innerHTML = html || '<div style="padding: 40px; text-align: center; color: #888;">沒有分類資料</div>';

    // Update summary
    summaryCategories.textContent = categories.length;
    summaryTasks.textContent = totalTasks;
    summaryImages.textContent = totalImages;

    // Add checkbox change handlers
    categoryList.querySelectorAll('input[type="checkbox"]').forEach(checkbox => {
        checkbox.addEventListener('change', updateSummary);
    });
}

/**
 * Update summary when checkboxes change
 */
function updateSummary() {
    const minImages = parseInt(minImagesInput.value) || 5;
    const maxImages = parseInt(maxImagesInput.value) || 50;

    let totalTasks = 0;
    let totalImages = 0;

    categoryList.querySelectorAll('input[type="checkbox"]:checked').forEach(checkbox => {
        const key = checkbox.dataset.key;
        const cat = categories.find(c => c.category_key === key);
        if (cat) {
            totalTasks++;
            totalImages += Math.min(cat.image_count, maxImages);
        }
    });

    summaryTasks.textContent = totalTasks;
    summaryImages.textContent = totalImages;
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
 * Start the batch upload process
 */
async function startUpload() {
    const projectId = cvatProjectSelect.value;
    const taskPrefix = taskPrefixInput.value.trim();
    const minImages = parseInt(minImagesInput.value) || 5;
    const maxImages = parseInt(maxImagesInput.value) || 50;

    if (!projectId) {
        alert('請選擇 Project');
        return;
    }

    if (!taskPrefix) {
        alert('請輸入 Task 前綴');
        return;
    }

    // Get selected categories
    const selectedCategories = [];
    categoryList.querySelectorAll('input[type="checkbox"]:checked').forEach(checkbox => {
        const key = checkbox.dataset.key;
        const cat = categories.find(c => c.category_key === key);
        if (cat) {
            // Calculate sample count if over limit
            const sampleCount = cat.image_count > maxImages ? Math.floor(maxImages / 5) : null;
            selectedCategories.push({
                category_key: cat.category_key,
                jujia_name: cat.jujia_name,
                type: cat.type,
                logs: cat.logs,
                sample_count: sampleCount
            });
        }
    });

    if (selectedCategories.length === 0) {
        alert('沒有選擇任何分類');
        return;
    }

    // Switch to progress view
    formSection.style.display = 'none';
    progressSection.classList.add('active');
    progressLog.innerHTML = '';

    try {
        addProgressLog('開始批次上傳流程...', 'info');
        addProgressLog(`將建立 ${selectedCategories.length} 個 Task`, 'info');
        setProgress(5);

        progressStatus.textContent = '正在擷取截圖並上傳...';

        // Call batch create API
        const response = await fetch('/api/cvat/create-batch-tasks', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                project_id: parseInt(projectId),
                task_prefix: taskPrefix,
                categories: selectedCategories
            })
        });

        if (!response.ok) {
            const errorData = await response.json();
            throw new Error(errorData.detail || 'Failed to create batch tasks');
        }

        const result = await response.json();

        // Log results
        setProgress(100);
        progressStatus.textContent = '上傳完成!';

        result.results.forEach(r => {
            if (r.success) {
                addProgressLog(`[成功] ${r.category_key}: ${r.image_count} 張圖片`, 'success');
            } else {
                addProgressLog(`[失敗] ${r.category_key}: ${r.error}`, 'error');
            }
        });

        addProgressLog(``, '');
        addProgressLog(`完成: ${result.successful_tasks}/${result.total_tasks} 個 Task, 共 ${result.total_images} 張圖片`, 'info');

        // Show result after a short delay
        setTimeout(() => {
            showResult(result);
        }, 1500);

    } catch (error) {
        console.error('Upload failed:', error);
        addProgressLog(`上傳失敗: ${error.message}`, 'error');
        progressStatus.textContent = '上傳失敗';

        setTimeout(() => {
            showResult({
                results: [],
                total_tasks: 0,
                successful_tasks: 0,
                total_images: 0,
                error: error.message
            });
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
function showResult(result) {
    progressSection.classList.remove('active');
    resultSection.classList.add('active');

    if (result.successful_tasks > 0) {
        resultIcon.textContent = result.successful_tasks === result.total_tasks ? '✅' : '⚠️';
        resultMessage.textContent = `成功建立 ${result.successful_tasks}/${result.total_tasks} 個 Task，共 ${result.total_images} 張圖片`;

        // Render task links
        const tasksHtml = result.results.map(r => {
            if (r.success) {
                return `
                    <div class="result-task-item success">
                        <span class="result-task-name">${escapeHtml(r.category_key)}</span>
                        <a href="${r.task_url}" target="_blank" class="result-task-link">
                            查看 Task #${r.task_id} (${r.image_count} 張)
                        </a>
                    </div>
                `;
            } else {
                return `
                    <div class="result-task-item failed">
                        <span class="result-task-name">${escapeHtml(r.category_key)}</span>
                        <span class="result-task-error">${escapeHtml(r.error)}</span>
                    </div>
                `;
            }
        }).join('');

        resultTasks.innerHTML = tasksHtml;

        // Clear session storage
        sessionStorage.removeItem('cvatBatchUploadLogs');
    } else {
        resultIcon.textContent = '❌';
        resultMessage.textContent = `上傳失敗: ${result.error || '未知錯誤'}`;
        resultTasks.innerHTML = '';
    }
}

/**
 * Get CSS class for log type
 */
function getTypeClass(type) {
    if (!type) return 'default';
    const typeLower = type.toLowerCase();
    if (typeLower.includes('vest') || typeLower.includes('背心')) {
        return 'no-safety-vest';
    }
    if (typeLower.includes('helmet') || typeLower.includes('安全帽')) {
        return 'no-helmet';
    }
    return 'default';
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
