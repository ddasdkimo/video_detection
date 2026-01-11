---
active: true
iteration: 4
max_iterations: 500
completion_promise: "COMPLETE"
started_at: "2026-01-11T14:34:34Z"
---

這是一個全新的專案，請依照以下需求實作完整程式碼：建立一個 Docker 化的 Web 工具，掛載本機資料夾作為 /data 與 /output，自動掃描 /data 下一層所有『內含至少一個 .ts 檔案』的資料夾作為鏡頭來源；提供 Web UI 與 API，可讓使用者複選鏡頭資料夾、設定時間區段（依檔名 YYYY-MM-DD_HH-MM-SS.ts 判斷）、設定 person 偵測信心值（預設 0.5）、設定 CPU 併發數量（預設 10）、以及設定抽樣方式為『每隔 N 秒抓一張 frame』（sample_interval_sec，由 UI 決定，預設 2 秒）。後端使用 Python + FastAPI，模型固定使用 Ultralytics YOLO yolo11n.pt（CPU only），僅偵測 person。每個鏡頭資料夾為一個獨立任務，任務流程為：掃描符合時間區段的 .ts → 依 sample_interval_sec 用 ffmpeg -ss 抽 frame → YOLO 偵測 → 任一 frame 命中即標記該 .ts 為命中 → 任務結束後若有命中檔案則使用 ffmpeg concat -c copy 合併成單一 mp4 輸出到 /output，否則標記為 not_found。系統需支援任務佇列與 CPU 併發限制、任務狀態（queued/processing/merging/done/not_found/failed/cancelled）、WebSocket 即時回報進度（以 processed_files / total_files 計算）、任務取消與刪除、完成後下載 mp4。實作時必須遵守以下工程流程與品質要求：1) 專案一開始即建立完整文件（README、架構說明、API 規格、目錄結構說明），2) 先建立測試架構並撰寫測試案例（單元測試與必要的整合測試），測試需涵蓋鏡頭掃描、時間過濾、抽樣邏輯、任務狀態流轉、取消行為、ffmpeg 呼叫封裝、API 回傳格式等，3) 明確標示並避免重複功能與耦合，模組需孤立（scanner、sampler、detector、worker、api 分離），4) 在任何功能實作或修改前，先補齊或調整對應測試與文件，5) 僅在測試覆蓋到位且文件同步更新後，才允許修改或新增程式碼，6) 每一次修改後都必須重新執行完整測試並確保全部通過，7) 嚴格避免未測試即修改、避免隱性 side effect。請以『測試與文件優先（tests/docs first）』的方式逐步推進實作，並在整個迭代過程中持續檢查測試覆蓋率、文件完整度、重複程式碼與設計一致性，直到整個專案達到可交付狀態。
