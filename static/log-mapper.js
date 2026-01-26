/**
 * Log Video Mapper Frontend
 */

// State
let cameras = [];
let owners = [];
let selectedOwners = [];
let selectedCameras = [];
let lastQueryResult = null;

// DOM Elements
const ownerListEl = document.getElementById('owner-list');
const cameraListEl = document.getElementById('camera-list');
const startTimeEl = document.getElementById('start-time');
const endTimeEl = document.getElementById('end-time');
const btnRefreshCameras = document.getElementById('btn-refresh-cameras');
const btnQuery = document.getElementById('btn-query');
const btnDownload = document.getElementById('btn-download');
const resultsSection = document.getElementById('results-section');
const statTotalLogs = document.getElementById('stat-total-logs');
const statMatchedFiles = document.getElementById('stat-matched-files');
const statTotalSize = document.getElementById('stat-total-size');
const fileListEl = document.getElementById('file-list');

// Initialize
document.addEventListener('DOMContentLoaded', () => {
    initializeTimeInputs();
    loadCameras();

    btnRefreshCameras.addEventListener('click', loadCameras);
    btnQuery.addEventListener('click', queryLogs);
    btnDownload.addEventListener('click', downloadFiles);
});

/**
 * Initialize time inputs with default values (today)
 */
function initializeTimeInputs() {
    const now = new Date();
    const today = now.toISOString().split('T')[0];

    startTimeEl.value = `${today}T00:00`;
    endTimeEl.value = `${today}T23:59`;
}

/**
 * Load cameras from API
 */
async function loadCameras() {
    if (ownerListEl) ownerListEl.innerHTML = '<p class="loading">載入中...</p>';
    cameraListEl.innerHTML = '<p class="loading">載入中...</p>';

    try {
        const response = await fetch('/api/log-mapper/cameras');
        if (!response.ok) {
            throw new Error(`HTTP error: ${response.status}`);
        }

        const data = await response.json();
        cameras = data.cameras || [];
        owners = data.owners || [];

        renderOwnerList();
        renderCameraList();
    } catch (error) {
        console.error('Failed to load cameras:', error);
        cameraListEl.innerHTML = `<p class="error">載入失敗: ${error.message}</p>`;
    }
}

/**
 * Render owner selection list
 */
function renderOwnerList() {
    if (!ownerListEl) return;

    if (owners.length === 0) {
        ownerListEl.innerHTML = '<p class="empty">沒有找到 Owner</p>';
        return;
    }

    const html = owners.map((owner, index) => {
        const isDefault = owner.is_default;
        const shortOwner = owner.owner.length > 20
            ? owner.owner.substring(0, 8) + '...' + owner.owner.substring(owner.owner.length - 8)
            : owner.owner;

        return `
            <label class="owner-checkbox-item ${isDefault ? 'default' : ''}">
                <input type="checkbox" name="owner" value="${index}"
                    ${isDefault ? 'checked' : ''}>
                <div class="owner-info">
                    <div class="owner-name" title="${escapeHtml(owner.owner)}">${escapeHtml(shortOwner)}</div>
                    <div class="owner-meta">${owner.camera_count} 個鏡頭</div>
                </div>
            </label>
        `;
    }).join('');

    ownerListEl.innerHTML = html;

    // Initialize selected owners (default ones)
    selectedOwners = owners.filter(o => o.is_default).map(o => o.owner);

    // Add change listeners
    ownerListEl.querySelectorAll('input[type="checkbox"]').forEach(checkbox => {
        checkbox.addEventListener('change', () => {
            updateSelectedOwners();
            renderCameraList();
        });
    });

    // Mark default items as selected
    ownerListEl.querySelectorAll('.owner-checkbox-item').forEach(item => {
        if (item.querySelector('input').checked) {
            item.classList.add('selected');
        }
    });
}

/**
 * Update selected owners array
 */
function updateSelectedOwners() {
    selectedOwners = [];
    ownerListEl.querySelectorAll('input[type="checkbox"]:checked').forEach(checkbox => {
        const index = parseInt(checkbox.value);
        selectedOwners.push(owners[index].owner);
        checkbox.closest('.owner-checkbox-item').classList.add('selected');
    });
    ownerListEl.querySelectorAll('input[type="checkbox"]:not(:checked)').forEach(checkbox => {
        checkbox.closest('.owner-checkbox-item').classList.remove('selected');
    });
}

/**
 * Render camera list with checkboxes for multi-select
 */
function renderCameraList() {
    // Filter cameras by selected owners
    const filteredCameras = selectedOwners.length > 0
        ? cameras.filter(cam => selectedOwners.includes(cam.owner))
        : cameras;

    if (filteredCameras.length === 0) {
        cameraListEl.innerHTML = '<p class="empty">沒有找到鏡頭 (請選擇 Owner)</p>';
        selectedCameras = [];
        return;
    }

    // Add select all controls
    const selectAllHtml = `
        <div class="select-all-controls">
            <button type="button" id="btn-select-all" class="btn btn-sm">全選</button>
            <button type="button" id="btn-deselect-all" class="btn btn-sm">取消全選</button>
            <span class="selected-count">已選擇: <strong id="selected-count">0</strong> / ${filteredCameras.length} 個</span>
        </div>
    `;

    const html = filteredCameras.map((cam) => {
        const localStatus = cam.has_local_folder
            ? '<span class="local-status available">有本地檔案</span>'
            : '<span class="local-status unavailable">無本地檔案</span>';

        // Find original index in cameras array
        const originalIndex = cameras.findIndex(c => c.cam_id === cam.cam_id);

        return `
            <label class="camera-checkbox-item ${!cam.has_local_folder ? 'disabled' : ''}" data-cam-id="${cam.cam_id}">
                <input type="checkbox" name="camera" value="${originalIndex}"
                    ${!cam.has_local_folder ? 'disabled' : ''}>
                <div class="camera-info">
                    <div class="camera-name">${escapeHtml(cam.cam_name)}</div>
                    <div class="camera-meta">
                        <span>ID: ${escapeHtml(cam.cam_id)}</span>
                        <span class="separator">|</span>
                        <span>${escapeHtml(cam.jujia_name)}</span>
                    </div>
                    ${localStatus}
                </div>
            </label>
        `;
    }).join('');

    cameraListEl.innerHTML = selectAllHtml + '<div class="camera-checkbox-list">' + html + '</div>';

    // Add change listeners for checkboxes
    cameraListEl.querySelectorAll('input[type="checkbox"]').forEach(checkbox => {
        checkbox.addEventListener('change', (e) => {
            updateSelectedCameras();
            const item = e.target.closest('.camera-checkbox-item');
            if (e.target.checked) {
                item.classList.add('selected');
            } else {
                item.classList.remove('selected');
            }
        });
    });

    // Select all button
    document.getElementById('btn-select-all').addEventListener('click', () => {
        cameraListEl.querySelectorAll('input[type="checkbox"]:not(:disabled)').forEach(cb => {
            cb.checked = true;
            cb.closest('.camera-checkbox-item').classList.add('selected');
        });
        updateSelectedCameras();
    });

    // Deselect all button
    document.getElementById('btn-deselect-all').addEventListener('click', () => {
        cameraListEl.querySelectorAll('input[type="checkbox"]').forEach(cb => {
            cb.checked = false;
            cb.closest('.camera-checkbox-item').classList.remove('selected');
        });
        updateSelectedCameras();
    });

    // Reset selected cameras
    selectedCameras = [];
    document.getElementById('selected-count').textContent = '0';
}

/**
 * Update selected cameras array based on checked checkboxes
 */
function updateSelectedCameras() {
    selectedCameras = [];
    cameraListEl.querySelectorAll('input[type="checkbox"]:checked').forEach(checkbox => {
        const index = parseInt(checkbox.value);
        selectedCameras.push(cameras[index]);
    });
    document.getElementById('selected-count').textContent = selectedCameras.length;
}

/**
 * Query logs using batch endpoint (owner-based querying)
 */
async function queryLogs() {
    if (selectedCameras.length === 0) {
        alert('請先選擇至少一個鏡頭');
        return;
    }

    if (selectedOwners.length === 0) {
        alert('請先選擇至少一個 Owner');
        return;
    }

    const startTime = startTimeEl.value;
    const endTime = endTimeEl.value;

    if (!startTime || !endTime) {
        alert('請設定開始和結束時間');
        return;
    }

    btnQuery.disabled = true;
    btnQuery.textContent = '查詢中...';

    try {
        // Use batch endpoint - query once per owner, not per camera
        const response = await fetch('/api/log-mapper/map-logs-batch', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({
                owners: selectedOwners,
                camera_ids: selectedCameras.map(c => c.cam_id),
                start_time: startTime + ':00',
                end_time: endTime + ':59',
            }),
        });

        if (!response.ok) {
            const errorData = await response.json();
            throw new Error(errorData.detail || `HTTP error: ${response.status}`);
        }

        const data = await response.json();

        // Transform batch response to match existing render format
        const allResults = {
            total_logs: data.total_logs,
            matched_files_count: data.total_matched_files,
            total_size_mb: data.total_size_mb,
            matched_files: [],
            cameras_queried: []
        };

        for (const camResult of data.cameras) {
            const cam = selectedCameras.find(c => c.jujia_name === camResult.jujia_name);
            if (cam) {
                allResults.cameras_queried.push(cam);
            }

            for (const file of camResult.matched_files) {
                allResults.matched_files.push({
                    ...file,
                    camera_name: camResult.camera_name,
                    jujia_name: camResult.jujia_name
                });
            }
        }

        lastQueryResult = allResults;
        renderResults(allResults);

        // Show query efficiency info
        console.log(`Query efficiency: ${selectedOwners.length} API call(s) for ${selectedCameras.length} cameras`);

    } catch (error) {
        console.error('Query failed:', error);
        alert(`查詢失敗: ${error.message}`);
    } finally {
        btnQuery.disabled = false;
        btnQuery.textContent = '查詢';
    }
}

/**
 * Render query results
 */
function renderResults(data) {
    resultsSection.style.display = 'block';

    // Update statistics
    statTotalLogs.textContent = data.total_logs;
    statMatchedFiles.textContent = data.matched_files_count;
    statTotalSize.textContent = data.total_size_mb.toFixed(2);

    // Render file list
    if (data.matched_files.length === 0) {
        fileListEl.innerHTML = '<p class="empty">沒有符合的檔案</p>';
        btnDownload.disabled = true;
    } else {
        // Group files by camera
        const filesByCamera = {};
        data.matched_files.forEach(file => {
            const camKey = file.camera_name || file.jujia_name || 'unknown';
            if (!filesByCamera[camKey]) {
                filesByCamera[camKey] = [];
            }
            filesByCamera[camKey].push(file);
        });

        let html = '';
        for (const [camName, files] of Object.entries(filesByCamera)) {
            html += `<div class="camera-files-group">
                <h4 class="camera-group-title">${escapeHtml(camName)} (${files.length} 個檔案)</h4>`;

            html += files.map(file => `
                <div class="file-item">
                    <div class="file-info">
                        <div class="file-name">${escapeHtml(file.filename)}</div>
                        <div class="file-meta">
                            <span>時間: ${escapeHtml(file.time_range)}</span>
                            <span class="separator">|</span>
                            <span>大小: ${file.size_mb.toFixed(2)} MB</span>
                            <span class="separator">|</span>
                            <span>告警數: ${file.log_count}</span>
                        </div>
                    </div>
                </div>
            `).join('');

            html += '</div>';
        }

        fileListEl.innerHTML = html;
        btnDownload.disabled = false;
    }

    // Scroll to results
    resultsSection.scrollIntoView({ behavior: 'smooth' });
}

/**
 * Download matched files as a single ZIP for all selected cameras
 */
async function downloadFiles() {
    if (!lastQueryResult || lastQueryResult.matched_files_count === 0) {
        alert('沒有可下載的檔案');
        return;
    }

    const startTime = startTimeEl.value;
    const endTime = endTimeEl.value;

    btnDownload.disabled = true;
    btnDownload.textContent = '準備下載中...';

    try {
        const response = await fetch('/api/log-mapper/download-batch', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({
                owners: selectedOwners,
                camera_ids: selectedCameras.map(c => c.cam_id),
                start_time: startTime + ':00',
                end_time: endTime + ':59',
            }),
        });

        if (!response.ok) {
            const errorData = await response.json();
            throw new Error(errorData.detail || `HTTP error: ${response.status}`);
        }

        // Get filename from header or generate one
        const disposition = response.headers.get('Content-Disposition');
        let filename = `logs_${startTime.split('T')[0]}.zip`;
        if (disposition) {
            const match = disposition.match(/filename="?([^"]+)"?/);
            if (match) {
                filename = match[1];
            }
        }

        // Download the file
        const blob = await response.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        window.URL.revokeObjectURL(url);
        document.body.removeChild(a);

    } catch (error) {
        console.error('Download failed:', error);
        alert(`下載失敗: ${error.message}`);
    } finally {
        btnDownload.disabled = false;
        btnDownload.textContent = '下載 ZIP 壓縮檔';
    }
}

/**
 * Escape HTML special characters
 */
function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}
