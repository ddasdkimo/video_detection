# 系統架構說明

## 總體架構

```
┌─────────────────────────────────────────────────────────────────┐
│                         Web Browser                              │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐  │
│  │   Web UI    │  │  REST API   │  │      WebSocket          │  │
│  └─────────────┘  └─────────────┘  └─────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                      FastAPI Application                         │
│  ┌─────────────────────────────────────────────────────────────┐│
│  │                      API Layer                               ││
│  │  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌─────────────┐ ││
│  │  │  Routes  │  │WebSocket │  │  Models  │  │   Config    │ ││
│  │  └──────────┘  └──────────┘  └──────────┘  └─────────────┘ ││
│  └─────────────────────────────────────────────────────────────┘│
│                              │                                   │
│  ┌─────────────────────────────────────────────────────────────┐│
│  │                     Worker Layer                             ││
│  │  ┌─────────────────┐  ┌─────────────────────────────────┐   ││
│  │  │  Task Manager   │  │       Task Worker Pool          │   ││
│  │  │  (Queue/State)  │  │  (ThreadPoolExecutor)           │   ││
│  │  └─────────────────┘  └─────────────────────────────────┘   ││
│  └─────────────────────────────────────────────────────────────┘│
│                              │                                   │
│  ┌─────────────────────────────────────────────────────────────┐│
│  │                    Core Modules                              ││
│  │  ┌──────────┐  ┌──────────┐  ┌──────────┐                   ││
│  │  │ Scanner  │  │ Sampler  │  │ Detector │                   ││
│  │  └──────────┘  └──────────┘  └──────────┘                   ││
│  └─────────────────────────────────────────────────────────────┘│
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                      External Dependencies                       │
│  ┌──────────┐  ┌──────────┐  ┌──────────────────────────────┐  │
│  │  FFmpeg  │  │  YOLO    │  │     File System              │  │
│  │          │  │ yolo11n  │  │  /data (input) /output       │  │
│  └──────────┘  └──────────┘  └──────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
```

## 模組說明

### 1. Scanner 模組 (`src/scanner/`)

**職責**：掃描與過濾影片檔案

- 掃描 `/data` 下一層目錄，找出包含 `.ts` 檔案的資料夾
- 解析檔名時間戳記 (`YYYY-MM-DD_HH-MM-SS.ts`)
- 根據時間區段過濾符合條件的檔案

**介面**：
```python
class Scanner:
    def scan_cameras(data_path: str) -> List[CameraFolder]
    def parse_filename_timestamp(filename: str) -> Optional[datetime]
    def filter_by_time_range(files: List[str], start: datetime, end: datetime) -> List[str]
```

### 2. Sampler 模組 (`src/sampler/`)

**職責**：從影片抽取 frame

- 使用 FFmpeg 以指定間隔抽取 frame
- 支援取消操作
- 回傳 frame 圖片資料

**介面**：
```python
class Sampler:
    def extract_frames(video_path: str, interval_sec: float) -> Generator[bytes, None, None]
    def extract_single_frame(video_path: str, timestamp_sec: float) -> Optional[bytes]
```

### 3. Detector 模組 (`src/detector/`)

**職責**：YOLO 人物偵測

- 載入 YOLO yolo11n.pt 模型（CPU only）
- 對 frame 進行人物偵測
- 回傳偵測結果（是否有人、信心值）

**介面**：
```python
class Detector:
    def __init__(confidence_threshold: float = 0.5)
    def detect_person(frame: bytes) -> DetectionResult
    def has_person(frame: bytes) -> bool
```

### 4. Worker 模組 (`src/worker/`)

**職責**：任務管理與執行

#### TaskManager
- 管理任務佇列
- 追蹤任務狀態
- 提供任務 CRUD 操作

#### TaskWorker
- 執行單一任務的完整流程
- 控制 CPU 併發（ThreadPoolExecutor）
- 觸發進度回報

**介面**：
```python
class TaskManager:
    def create_task(params: TaskParams) -> Task
    def get_task(task_id: str) -> Optional[Task]
    def cancel_task(task_id: str) -> bool
    def delete_task(task_id: str) -> bool
    def list_tasks() -> List[Task]

class TaskWorker:
    async def process_task(task: Task) -> None
```

### 5. API 模組 (`src/api/`)

**職責**：HTTP API 與 WebSocket

- REST API 端點
- WebSocket 即時進度推送
- 靜態檔案服務

## 資料流程

### 任務處理流程

```
1. 使用者透過 UI 選擇鏡頭、設定參數
                    │
                    ▼
2. API 建立任務，加入佇列 (status: queued)
                    │
                    ▼
3. Worker 從佇列取出任務 (status: processing)
                    │
                    ▼
4. Scanner 過濾符合時間區段的 .ts 檔案
                    │
                    ▼
5. 對每個 .ts 檔案：
   ├── Sampler 抽取 frames
   ├── Detector 偵測每個 frame
   ├── 任一 frame 命中即標記該 .ts
   └── 透過 WebSocket 回報進度
                    │
                    ▼
6. 若有命中檔案 (status: merging)
   └── FFmpeg 合併成 MP4
                    │
                    ▼
7. 完成 (status: done/not_found)
```

## 併發控制

- 使用 `ThreadPoolExecutor` 控制 CPU 併發數
- 每個任務獨立執行，不會互相阻塞
- 支援任務取消（透過 threading.Event）

## 錯誤處理

- 單一檔案處理失敗不影響整體任務
- 嚴重錯誤會將任務標記為 `failed`
- 所有錯誤都會記錄到日誌

## 擴展性考量

- 模組化設計，各模組可獨立測試與替換
- 設定透過環境變數注入
- 未來可擴展支援 GPU 加速
