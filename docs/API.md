# API 規格文件

## 基本資訊

- **Base URL**: `http://localhost:8000`
- **API 版本**: v1
- **Content-Type**: `application/json`

---

## 鏡頭資料夾 API

### 取得所有鏡頭資料夾

列出 `/data` 下所有包含 `.ts` 檔案的資料夾。

**Request**
```
GET /api/cameras
```

**Response**
```json
{
  "cameras": [
    {
      "name": "jujia_A1",
      "path": "/data/jujia_A1",
      "file_count": 150,
      "earliest_time": "2026-01-06T10:53:04",
      "latest_time": "2026-01-07T20:35:27"
    }
  ]
}
```

**Response Fields**

| Field | Type | Description |
|-------|------|-------------|
| `name` | string | 資料夾名稱 |
| `path` | string | 完整路徑 |
| `file_count` | integer | .ts 檔案數量 |
| `earliest_time` | string (ISO 8601) | 最早檔案時間 |
| `latest_time` | string (ISO 8601) | 最晚檔案時間 |

---

## 任務 API

### 建立任務

為選定的鏡頭資料夾建立偵測任務。

**Request**
```
POST /api/tasks
Content-Type: application/json

{
  "cameras": ["jujia_A1", "jujia_A2"],
  "start_time": "2026-01-06T10:00:00",
  "end_time": "2026-01-06T18:00:00",
  "confidence_threshold": 0.5,
  "sample_interval_sec": 2,
  "max_workers": 10
}
```

**Request Fields**

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `cameras` | string[] | Yes | - | 鏡頭資料夾名稱列表 |
| `start_time` | string (ISO 8601) | Yes | - | 開始時間 |
| `end_time` | string (ISO 8601) | Yes | - | 結束時間 |
| `confidence_threshold` | float | No | 0.5 | 偵測信心值閾值 (0-1) |
| `sample_interval_sec` | float | No | 2 | 抽樣間隔（秒） |
| `max_workers` | integer | No | 10 | CPU 併發數量 |

**Response**
```json
{
  "tasks": [
    {
      "id": "task_abc123",
      "camera": "jujia_A1",
      "status": "queued",
      "created_at": "2026-01-11T22:00:00Z"
    }
  ]
}
```

---

### 取得所有任務

**Request**
```
GET /api/tasks
```

**Query Parameters**

| Parameter | Type | Description |
|-----------|------|-------------|
| `status` | string | 過濾特定狀態 |

**Response**
```json
{
  "tasks": [
    {
      "id": "task_abc123",
      "camera": "jujia_A1",
      "status": "processing",
      "progress": {
        "processed_files": 45,
        "total_files": 150,
        "percentage": 30.0
      },
      "created_at": "2026-01-11T22:00:00Z",
      "started_at": "2026-01-11T22:00:05Z",
      "params": {
        "start_time": "2026-01-06T10:00:00",
        "end_time": "2026-01-06T18:00:00",
        "confidence_threshold": 0.5,
        "sample_interval_sec": 2
      }
    }
  ]
}
```

---

### 取得單一任務

**Request**
```
GET /api/tasks/{task_id}
```

**Response**
```json
{
  "id": "task_abc123",
  "camera": "jujia_A1",
  "status": "done",
  "progress": {
    "processed_files": 150,
    "total_files": 150,
    "percentage": 100.0
  },
  "result": {
    "matched_files": 25,
    "output_file": "/output/task_abc123.mp4",
    "output_size_bytes": 524288000
  },
  "created_at": "2026-01-11T22:00:00Z",
  "started_at": "2026-01-11T22:00:05Z",
  "completed_at": "2026-01-11T22:15:30Z"
}
```

---

### 取消任務

**Request**
```
POST /api/tasks/{task_id}/cancel
```

**Response**
```json
{
  "id": "task_abc123",
  "status": "cancelled",
  "message": "Task cancelled successfully"
}
```

**Error Response** (400 Bad Request)
```json
{
  "error": "Cannot cancel task in status: done"
}
```

---

### 刪除任務

**Request**
```
DELETE /api/tasks/{task_id}
```

**Response**
```json
{
  "message": "Task deleted successfully"
}
```

---

### 下載輸出檔案

**Request**
```
GET /api/tasks/{task_id}/download
```

**Response**
- Content-Type: `video/mp4`
- Content-Disposition: `attachment; filename="task_abc123.mp4"`

**Error Response** (404 Not Found)
```json
{
  "error": "Output file not found or task not completed"
}
```

---

## WebSocket API

### 即時進度更新

**Connection**
```
WS /api/ws/tasks
```

**Server Messages**

任務狀態更新：
```json
{
  "type": "task_update",
  "task_id": "task_abc123",
  "status": "processing",
  "progress": {
    "processed_files": 45,
    "total_files": 150,
    "percentage": 30.0
  }
}
```

任務完成：
```json
{
  "type": "task_complete",
  "task_id": "task_abc123",
  "status": "done",
  "result": {
    "matched_files": 25,
    "output_file": "/output/task_abc123.mp4"
  }
}
```

錯誤通知：
```json
{
  "type": "task_error",
  "task_id": "task_abc123",
  "status": "failed",
  "error": "FFmpeg processing failed"
}
```

---

## 狀態碼

| Code | Description |
|------|-------------|
| 200 | 成功 |
| 201 | 建立成功 |
| 400 | 請求參數錯誤 |
| 404 | 資源不存在 |
| 500 | 伺服器內部錯誤 |

---

## 任務狀態說明

| Status | Description |
|--------|-------------|
| `queued` | 等待處理 |
| `processing` | 正在處理影片檔案 |
| `merging` | 正在合併輸出影片 |
| `done` | 完成，已產生輸出檔案 |
| `not_found` | 完成，但未偵測到人物 |
| `failed` | 處理失敗 |
| `cancelled` | 已被取消 |
