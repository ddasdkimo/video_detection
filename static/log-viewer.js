/**
 * Log Viewer Frontend
 */

// API endpoints (using local proxy to avoid CORS)
const LOGS_API = '/api/log-mapper/logs/filter';
const IMAGE_API_BASE = '/api/log-mapper/logs/image?key=';

// State
let allLogs = [];  // Store all logs for filtering
let activeTypeFilters = new Set();  // Active type filters
let scoreFilterValue = 0;  // Score filter value (0-100)
let scoreFilterOperator = 'gte';  // 'gte' or 'lte'
let cameraInfo = {};  // camera_id -> {jujia_name, has_local_folder}
let matchedFiles = {};  // log.id -> {matched: true/false, filename: ...}
let selectedLogs = new Set();  // Selected log IDs for CVAT upload

// DOM Elements
const filterOwner = document.getElementById('filter-owner');
const filterStart = document.getElementById('filter-start');
const filterEnd = document.getElementById('filter-end');
const btnSearch = document.getElementById('btn-search');
const cardsContainer = document.getElementById('cards-container');
const statsBar = document.getElementById('stats-bar');
const statTotal = document.getElementById('stat-total');
const statFiltered = document.getElementById('stat-filtered');
const statCameras = document.getElementById('stat-cameras');
const statTypes = document.getElementById('stat-types');
const filterBar = document.getElementById('filter-bar');
const filterChips = document.getElementById('filter-chips');
const scoreOperator = document.getElementById('score-operator');
const scoreSlider = document.getElementById('score-slider');
const scoreValue = document.getElementById('score-value');
const btnClearFilter = document.getElementById('btn-clear-filter');
const btnSelectAll = document.getElementById('btn-select-all');
const imageModal = document.getElementById('image-modal');
const modalImage = document.getElementById('modal-image');
const modalClose = document.getElementById('modal-close');
const selectionBar = document.getElementById('selection-bar');
const selectionCountEl = document.getElementById('selection-count');
const btnUploadCvat = document.getElementById('btn-upload-cvat');
const btnBatchUpload = document.getElementById('btn-batch-upload');
const btnClearSelection = document.getElementById('btn-clear-selection');

// Initialize
document.addEventListener('DOMContentLoaded', () => {
    initializeTimeInputs();
    btnSearch.addEventListener('click', searchLogs);
    modalClose.addEventListener('click', closeModal);
    imageModal.addEventListener('click', (e) => {
        if (e.target === imageModal) closeModal();
    });
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') closeModal();
    });

    // Score operator
    scoreOperator.addEventListener('change', () => {
        scoreFilterOperator = scoreOperator.value;
        applyFilters();
    });

    // Score slider
    scoreSlider.addEventListener('input', () => {
        scoreFilterValue = parseInt(scoreSlider.value);
        scoreValue.textContent = scoreFilterValue + '%';
        applyFilters();
    });

    // Clear filter button
    btnClearFilter.addEventListener('click', clearFilters);

    // Select all button
    btnSelectAll.addEventListener('click', selectAllWithVideo);

    // Selection bar buttons
    btnUploadCvat.addEventListener('click', goToCvatUpload);
    btnBatchUpload.addEventListener('click', goToBatchUpload);
    btnClearSelection.addEventListener('click', clearSelection);
});

/**
 * Initialize time inputs with default values (today)
 */
function initializeTimeInputs() {
    const now = new Date();
    const today = now.toISOString().split('T')[0];
    filterStart.value = `${today}T00:00`;
    filterEnd.value = `${today}T23:59`;
}

/**
 * Fetch camera info to know which cameras have local folders
 */
async function fetchCameraInfo() {
    try {
        const response = await fetch('/api/log-mapper/cameras');
        if (response.ok) {
            const data = await response.json();
            cameraInfo = {};
            (data.cameras || []).forEach(cam => {
                cameraInfo[String(cam.cam_id)] = {
                    jujia_name: cam.jujia_name,
                    has_local_folder: cam.has_local_folder,
                    cam_name: cam.cam_name
                };
            });
        }
    } catch (error) {
        console.error('Failed to fetch camera info:', error);
    }
}

/**
 * Check which logs have matching video files using batch API
 */
async function checkMatchedFiles(logs, startTime, endTime) {
    matchedFiles = {};

    if (logs.length === 0) return;

    // Get unique camera IDs that have local folders
    const cameraIds = [...new Set(logs.map(log => String(log.camera_id)))]
        .filter(camId => cameraInfo[camId]?.has_local_folder);

    if (cameraIds.length === 0) return;

    try {
        const response = await fetch('/api/log-mapper/map-logs-batch', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                owners: [filterOwner.value],
                camera_ids: cameraIds,
                start_time: startTime + ':00',
                end_time: endTime + ':59'
            })
        });

        if (response.ok) {
            const data = await response.json();

            // Build lookup: for each camera, what time ranges have files
            const fileTimeRanges = {};
            (data.cameras || []).forEach(cam => {
                const camId = Object.keys(cameraInfo).find(
                    id => cameraInfo[id].jujia_name === cam.jujia_name
                );
                if (camId) {
                    fileTimeRanges[camId] = (cam.matched_files || []).map(f => ({
                        filename: f.filename,
                        time_range: f.time_range
                    }));
                }
            });

            // Mark logs that have matching files
            logs.forEach(log => {
                const camId = String(log.camera_id);
                const logTime = new Date(log.time);
                const files = fileTimeRanges[camId] || [];

                // Check if log time falls within any file's time range
                const matched = files.find(f => {
                    // Parse time range like "08:02:34 ~ 08:07:34"
                    const [start, end] = f.time_range.split(' ~ ');
                    const logHMS = logTime.toTimeString().slice(0, 8);
                    return logHMS >= start && logHMS <= end;
                });

                matchedFiles[log.id] = matched ? {
                    matched: true,
                    filename: matched.filename
                } : { matched: false };
            });
        }
    } catch (error) {
        console.error('Failed to check matched files:', error);
    }
}

/**
 * Search logs from API
 */
async function searchLogs() {
    const owner = filterOwner.value;
    const startTime = filterStart.value;
    const endTime = filterEnd.value;

    if (!startTime || !endTime) {
        alert('請選擇開始和結束時間');
        return;
    }

    btnSearch.disabled = true;
    btnSearch.textContent = '查詢中...';
    showLoading();

    try {
        const response = await fetch(LOGS_API, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({
                owner: owner,
                start_time: startTime + ':00',
                end_time: endTime + ':59',
                page: 1,
                per_page: 1000000,
            }),
        });

        if (!response.ok) {
            throw new Error(`HTTP error: ${response.status}`);
        }

        const data = await response.json();
        allLogs = data.logs || [];

        // Reset filters
        activeTypeFilters.clear();
        scoreFilterValue = 0;
        scoreFilterOperator = 'gte';
        scoreOperator.value = 'gte';
        scoreSlider.value = 0;
        scoreValue.textContent = '0%';

        // Fetch camera info for video matching
        await fetchCameraInfo();

        // Check which logs have matching video files
        await checkMatchedFiles(allLogs, startTime, endTime);

        // Render type filter chips
        renderTypeChips(allLogs);

        // Render stats and cards
        renderStats(allLogs, allLogs);
        renderCards(allLogs);

    } catch (error) {
        console.error('Search failed:', error);
        showError(`查詢失敗: ${error.message}`);
    } finally {
        btnSearch.disabled = false;
        btnSearch.textContent = '查詢';
    }
}

/**
 * Show loading state
 */
function showLoading() {
    cardsContainer.innerHTML = `
        <div class="loading-spinner">
            <div class="spinner"></div>
            <p>載入中...</p>
        </div>
    `;
    statsBar.style.display = 'none';
}

/**
 * Show error state
 */
function showError(message) {
    cardsContainer.innerHTML = `
        <div class="empty-state">
            <div class="empty-state-icon">❌</div>
            <p>${escapeHtml(message)}</p>
        </div>
    `;
}

/**
 * Render statistics
 */
function renderStats(allLogs, filteredLogs) {
    if (allLogs.length === 0) {
        statsBar.style.display = 'none';
        filterBar.style.display = 'none';
        return;
    }

    const cameras = new Set(filteredLogs.map(log => log.camera_id));
    const types = new Set(allLogs.map(log => log.type));

    statTotal.textContent = allLogs.length;
    statFiltered.textContent = filteredLogs.length;
    statCameras.textContent = cameras.size;
    statTypes.textContent = types.size;
    statsBar.style.display = 'flex';
    filterBar.style.display = 'flex';
}

/**
 * Render type filter chips
 */
function renderTypeChips(logs) {
    // Count logs by type
    const typeCounts = {};
    logs.forEach(log => {
        const type = log.type || 'Unknown';
        typeCounts[type] = (typeCounts[type] || 0) + 1;
    });

    // Sort by count descending
    const sortedTypes = Object.entries(typeCounts).sort((a, b) => b[1] - a[1]);

    const html = sortedTypes.map(([type, count]) => {
        const typeClass = getTypeClass(type);
        return `
            <div class="filter-chip ${typeClass}" data-type="${escapeHtml(type)}">
                <span>${escapeHtml(type)}</span>
                <span class="chip-count">${count}</span>
            </div>
        `;
    }).join('');

    filterChips.innerHTML = html;

    // Add click handlers
    filterChips.querySelectorAll('.filter-chip').forEach(chip => {
        chip.addEventListener('click', () => {
            const type = chip.dataset.type;
            if (activeTypeFilters.has(type)) {
                activeTypeFilters.delete(type);
                chip.classList.remove('active');
            } else {
                activeTypeFilters.add(type);
                chip.classList.add('active');
            }
            applyFilters();
        });
    });
}

/**
 * Apply filters and re-render cards
 */
function applyFilters() {
    let filtered = allLogs;

    // Filter by type
    if (activeTypeFilters.size > 0) {
        filtered = filtered.filter(log => activeTypeFilters.has(log.type));
    }

    // Filter by score
    if (scoreFilterValue > 0) {
        filtered = filtered.filter(log => {
            const score = parseFloat(log.score) * 100;
            if (scoreFilterOperator === 'gte') {
                return score >= scoreFilterValue;
            } else {
                return score <= scoreFilterValue;
            }
        });
    }

    renderStats(allLogs, filtered);
    renderCards(filtered);
}

/**
 * Clear all filters
 */
function clearFilters() {
    activeTypeFilters.clear();
    scoreFilterValue = 0;
    scoreFilterOperator = 'gte';
    scoreOperator.value = 'gte';
    scoreSlider.value = 0;
    scoreValue.textContent = '0%';

    // Remove active class from all chips
    filterChips.querySelectorAll('.filter-chip').forEach(chip => {
        chip.classList.remove('active');
    });

    applyFilters();
}

/**
 * Render log cards
 */
function renderCards(logs) {
    if (logs.length === 0) {
        cardsContainer.innerHTML = `
            <div class="empty-state">
                <div class="empty-state-icon">📭</div>
                <p>沒有找到任何告警記錄</p>
            </div>
        `;
        return;
    }

    // Sort by time descending (newest first)
    logs.sort((a, b) => new Date(b.time) - new Date(a.time));

    const html = `
        <div class="cards-grid">
            ${logs.map(log => renderCard(log)).join('')}
        </div>
    `;

    cardsContainer.innerHTML = html;

    // Add click handlers for images
    cardsContainer.querySelectorAll('.card-image').forEach(img => {
        img.addEventListener('click', () => {
            // Only open modal if image is loaded
            if (img.classList.contains('loaded')) {
                openModal(img.dataset.fullUrl);
            }
        });
    });

    // Add checkbox change handlers
    cardsContainer.querySelectorAll('.card-checkbox input[type="checkbox"]').forEach(checkbox => {
        checkbox.addEventListener('change', (e) => {
            const logId = parseInt(e.target.dataset.logId);
            const card = e.target.closest('.log-card');

            if (e.target.checked) {
                selectedLogs.add(logId);
                card.classList.add('selected');
            } else {
                selectedLogs.delete(logId);
                card.classList.remove('selected');
            }

            updateSelectionBar();
        });
    });

    // Initialize lazy loading
    initLazyLoading();
}

/**
 * Render a single card (with lazy loading placeholder)
 */
function renderCard(log) {
    const imageUrl = getImageUrl(log.key);
    const typeClass = getTypeClass(log.type);
    const time = formatTime(log.time);
    const score = (parseFloat(log.score) * 100).toFixed(1);

    // Get camera and video info
    const camId = String(log.camera_id);
    const cam = cameraInfo[camId] || {};
    const camName = cam.jujia_name || cam.cam_name || `ID: ${camId}`;
    const videoMatch = matchedFiles[log.id] || {};

    // Video status badge and download buttons
    let videoStatusHtml = '';
    let downloadButtonsHtml = '';

    if (cam.has_local_folder) {
        if (videoMatch.matched) {
            const downloadVideoUrl = `/api/log-mapper/download-video?jujia_name=${encodeURIComponent(cam.jujia_name)}&filename=${encodeURIComponent(videoMatch.filename)}`;
            const downloadFrameUrl = `/api/log-mapper/download-frame?jujia_name=${encodeURIComponent(cam.jujia_name)}&filename=${encodeURIComponent(videoMatch.filename)}&timestamp=${encodeURIComponent(log.time)}`;

            videoStatusHtml = `
                <div class="video-status matched" title="${escapeHtml(videoMatch.filename)}">
                    <span class="video-icon">🎬</span>
                    <span>有影片</span>
                </div>`;

            downloadButtonsHtml = `
                <div class="card-downloads">
                    <a href="${imageUrl}" download class="download-btn" title="下載告警圖片">
                        <span>🖼️</span>
                    </a>
                    <a href="${downloadVideoUrl}" class="download-btn" title="下載影片 (${escapeHtml(videoMatch.filename)})">
                        <span>📹</span>
                    </a>
                    <a href="${downloadFrameUrl}" class="download-btn" title="下載前後5秒截圖 (ZIP)">
                        <span>🎯</span>
                    </a>
                </div>`;
        } else {
            videoStatusHtml = `
                <div class="video-status no-match">
                    <span class="video-icon">📁</span>
                    <span>無對應影片</span>
                </div>`;

            downloadButtonsHtml = `
                <div class="card-downloads">
                    <a href="${imageUrl}" download class="download-btn" title="下載告警圖片">
                        <span>🖼️</span>
                    </a>
                </div>`;
        }
    } else {
        videoStatusHtml = `
            <div class="video-status no-folder">
                <span class="video-icon">❌</span>
                <span>無本地資料夾</span>
            </div>`;

        downloadButtonsHtml = `
            <div class="card-downloads">
                <a href="${imageUrl}" download class="download-btn" title="下載告警圖片">
                    <span>🖼️</span>
                </a>
            </div>`;
    }

    // Checkbox for selection (only enabled if video matched)
    const canSelect = videoMatch.matched;
    const isSelected = selectedLogs.has(log.id);
    const checkboxHtml = `
        <div class="card-checkbox">
            <input type="checkbox"
                   data-log-id="${log.id}"
                   ${canSelect ? '' : 'disabled'}
                   ${isSelected ? 'checked' : ''}
                   title="${canSelect ? '選擇此項目' : '無影片無法選擇'}">
        </div>`;

    // Use data-src for lazy loading instead of src
    return `
        <div class="log-card ${isSelected ? 'selected' : ''}" data-log-id="${log.id}">
            <div class="card-image-container">
                ${checkboxHtml}
                <img class="card-image lazy-image"
                     data-src="${imageUrl}"
                     data-full-url="${imageUrl}"
                     alt="Alert image"
                     src="data:image/svg+xml,<svg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 200 200%22><rect fill=%22%23f5f5f5%22 width=%22200%22 height=%22200%22/><text x=%2250%%22 y=%2250%%22 dominant-baseline=%22middle%22 text-anchor=%22middle%22 fill=%22%23ccc%22 font-size=%2214%22>載入中...</text></svg>">
                <div class="image-loader"></div>
                ${videoStatusHtml}
                ${downloadButtonsHtml}
            </div>
            <div class="card-content">
                <span class="card-type ${typeClass}">${escapeHtml(log.type)}</span>
                <div class="card-message">${escapeHtml(log.mesg)}</div>
                <div class="card-meta">
                    <div class="card-meta-item">
                        <span class="card-meta-label">時間</span>
                        <span class="card-meta-value">${time}</span>
                    </div>
                    <div class="card-meta-item">
                        <span class="card-meta-label">鏡頭</span>
                        <span class="card-meta-value">${escapeHtml(camName)}</span>
                    </div>
                    <div class="card-meta-item">
                        <span class="card-meta-label">信心度</span>
                        <span class="card-meta-value score">${score}%</span>
                    </div>
                    <div class="card-meta-item">
                        <span class="card-meta-label">區域</span>
                        <span class="card-meta-value">${escapeHtml(log.mask_name)}</span>
                    </div>
                </div>
            </div>
        </div>
    `;
}

/**
 * Initialize lazy loading for images using Intersection Observer
 */
function initLazyLoading() {
    const lazyImages = document.querySelectorAll('.lazy-image');

    const imageObserver = new IntersectionObserver((entries, observer) => {
        entries.forEach(entry => {
            if (entry.isIntersecting) {
                const img = entry.target;
                const src = img.dataset.src;

                if (src) {
                    // Show loader
                    const loader = img.parentElement.querySelector('.image-loader');
                    if (loader) loader.classList.add('active');

                    // Create a new image to preload
                    const tempImg = new Image();
                    tempImg.onload = () => {
                        img.src = src;
                        img.classList.add('loaded');
                        if (loader) loader.classList.remove('active');
                    };
                    tempImg.onerror = () => {
                        img.src = "data:image/svg+xml,<svg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 200 200%22><rect fill=%22%23f0f0f0%22 width=%22200%22 height=%22200%22/><text x=%2250%%22 y=%2250%%22 dominant-baseline=%22middle%22 text-anchor=%22middle%22 fill=%22%23888%22>No Image</text></svg>";
                        img.classList.add('loaded');
                        if (loader) loader.classList.remove('active');
                    };
                    tempImg.src = src;
                }

                // Stop observing this image
                observer.unobserve(img);
            }
        });
    }, {
        root: null,
        rootMargin: '100px', // Start loading 100px before image enters viewport
        threshold: 0.1
    });

    lazyImages.forEach(img => {
        imageObserver.observe(img);
    });
}

/**
 * Get image URL from log key
 * Key format: /app/image/kafka_notify_images/production/20260121/xxx.jpg
 * Result: /api/log-mapper/logs/image?key=/app/image/kafka_notify_images/...
 */
function getImageUrl(key) {
    if (!key) return '';
    return IMAGE_API_BASE + key;
}

/**
 * Get CSS class for log type
 */
function getTypeClass(type) {
    if (!type) return 'default';

    const typeLower = type.toLowerCase();
    if (typeLower.includes('vest') || typeLower.includes('背心') || typeLower.includes('背帶')) {
        return 'no-safety-vest';
    }
    if (typeLower.includes('helmet') || typeLower.includes('安全帽')) {
        return 'no-helmet';
    }
    return 'default';
}

/**
 * Format timestamp
 */
function formatTime(timeStr) {
    if (!timeStr) return '-';

    try {
        const date = new Date(timeStr);
        return date.toLocaleString('zh-TW', {
            month: '2-digit',
            day: '2-digit',
            hour: '2-digit',
            minute: '2-digit',
            second: '2-digit',
        });
    } catch {
        return timeStr;
    }
}

/**
 * Open image modal
 */
function openModal(imageUrl) {
    modalImage.src = imageUrl;
    imageModal.classList.add('active');
    document.body.style.overflow = 'hidden';
}

/**
 * Close image modal
 */
function closeModal() {
    imageModal.classList.remove('active');
    document.body.style.overflow = '';
    modalImage.src = '';
}

/**
 * Update selection bar visibility and count
 */
function updateSelectionBar() {
    const count = selectedLogs.size;
    selectionCountEl.textContent = count;

    if (count > 0) {
        selectionBar.classList.add('active');
    } else {
        selectionBar.classList.remove('active');
    }
}

/**
 * Select all logs that have matched video files
 */
function selectAllWithVideo() {
    // Get all logs that have matched video files and are currently visible
    const visibleCards = cardsContainer.querySelectorAll('.log-card');

    visibleCards.forEach(card => {
        const checkbox = card.querySelector('input[type="checkbox"]');
        if (checkbox && !checkbox.disabled) {
            const logId = parseInt(checkbox.dataset.logId);
            if (!selectedLogs.has(logId)) {
                selectedLogs.add(logId);
                checkbox.checked = true;
                card.classList.add('selected');
            }
        }
    });

    updateSelectionBar();
}

/**
 * Clear all selections
 */
function clearSelection() {
    selectedLogs.clear();
    cardsContainer.querySelectorAll('.log-card.selected').forEach(card => {
        card.classList.remove('selected');
        const checkbox = card.querySelector('input[type="checkbox"]');
        if (checkbox) checkbox.checked = false;
    });
    updateSelectionBar();
}

/**
 * Go to CVAT upload page with selected logs
 */
function goToCvatUpload() {
    if (selectedLogs.size === 0) {
        alert('請先選擇要上傳的項目');
        return;
    }

    // Get selected log details
    const selectedLogDetails = allLogs
        .filter(log => selectedLogs.has(log.id))
        .map(log => {
            const camId = String(log.camera_id);
            const cam = cameraInfo[camId] || {};
            const videoMatch = matchedFiles[log.id] || {};
            return {
                id: log.id,
                time: log.time,
                type: log.type,
                camera_id: camId,
                jujia_name: cam.jujia_name,
                filename: videoMatch.filename
            };
        });

    // Store in sessionStorage and navigate
    sessionStorage.setItem('cvatUploadLogs', JSON.stringify(selectedLogDetails));
    window.location.href = 'cvat-upload.html';
}

/**
 * Go to batch CVAT upload page with selected logs
 */
function goToBatchUpload() {
    if (selectedLogs.size === 0) {
        alert('請先選擇要上傳的項目');
        return;
    }

    // Get selected log details
    const selectedLogDetails = allLogs
        .filter(log => selectedLogs.has(log.id))
        .map(log => {
            const camId = String(log.camera_id);
            const cam = cameraInfo[camId] || {};
            const videoMatch = matchedFiles[log.id] || {};
            return {
                id: log.id,
                time: log.time,
                type: log.type,
                camera_id: camId,
                jujia_name: cam.jujia_name,
                filename: videoMatch.filename
            };
        });

    // Store in sessionStorage and navigate
    sessionStorage.setItem('cvatBatchUploadLogs', JSON.stringify(selectedLogDetails));
    window.location.href = 'cvat-batch-upload.html';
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
