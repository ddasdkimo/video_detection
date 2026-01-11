# Video Person Detection Tool

一個 Docker 化的 Web 工具，用於掃描監控影片資料夾並偵測其中是否有人物出現。

## 功能特點

- **自動掃描鏡頭資料夾**：自動掃描 `/data` 下所有包含 `.ts` 檔案的資料夾
- **時間區段過濾**：依據檔名時間戳記 (`YYYY-MM-DD_HH-MM-SS.ts`) 過濾影片
- **YOLO 人物偵測**：使用 Ultralytics YOLO yolo11n.pt 模型進行 CPU 人物偵測
- **智慧抽樣**：可設定抽樣間隔（預設每 2 秒抓一張 frame）
- **自動合併輸出**：偵測到人物的影片會自動合併成單一 MP4
- **即時進度回報**：透過 WebSocket 即時顯示任務進度
- **Web UI**：友善的網頁介面操作

## 系統需求

- Docker & Docker Compose
- 掛載的影片資料目錄

## 快速開始

```bash
# 建置並啟動
docker-compose up --build

# 訪問 Web UI
open http://localhost:8000
```

## 目錄結構

```
video_detection/
├── README.md                 # 專案說明文件
├── docs/
│   ├── ARCHITECTURE.md       # 系統架構說明
│   └── API.md                # API 規格文件
├── src/
│   ├── __init__.py
│   ├── main.py               # FastAPI 應用程式進入點
│   ├── config.py             # 設定管理
│   ├── models.py             # Pydantic 資料模型
│   ├── scanner/              # 鏡頭資料夾掃描模組
│   │   ├── __init__.py
│   │   └── scanner.py
│   ├── sampler/              # Frame 抽樣模組
│   │   ├── __init__.py
│   │   └── sampler.py
│   ├── detector/             # YOLO 偵測模組
│   │   ├── __init__.py
│   │   └── detector.py
│   ├── worker/               # 任務處理模組
│   │   ├── __init__.py
│   │   ├── task_manager.py
│   │   └── task_worker.py
│   └── api/                  # API 路由模組
│       ├── __init__.py
│       ├── routes.py
│       └── websocket.py
├── static/                   # 前端靜態檔案
│   ├── index.html
│   ├── app.js
│   └── style.css
├── tests/                    # 測試目錄
│   ├── __init__.py
│   ├── conftest.py           # pytest 共用 fixtures
│   ├── test_scanner.py
│   ├── test_sampler.py
│   ├── test_detector.py
│   ├── test_worker.py
│   ├── test_api.py
│   └── test_integration.py
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── requirements-dev.txt
└── pyproject.toml
```

## 設定選項

| 參數 | 說明 | 預設值 |
|------|------|--------|
| `confidence_threshold` | Person 偵測信心值 | 0.5 |
| `max_workers` | CPU 併發數量 | 10 |
| `sample_interval_sec` | 抽樣間隔（秒） | 2 |

## 任務狀態

- `queued`: 等待處理
- `processing`: 處理中
- `merging`: 合併影片中
- `done`: 完成（有偵測到人物）
- `not_found`: 完成（未偵測到人物）
- `failed`: 失敗
- `cancelled`: 已取消

## 開發

```bash
# 安裝開發依賴
pip install -r requirements-dev.txt

# 執行測試
pytest

# 執行測試並顯示覆蓋率
pytest --cov=src --cov-report=html
```

## 授權

MIT License
