"""Log Video Mapper API for mapping alert logs to local video files."""
import io
import os
import re
import zipfile
from datetime import datetime, timedelta
from typing import List, Optional

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from src.config import get_config


# External API endpoints
CAMERA_LIGHT_API = "http://192.168.53.77:30000/proxy/camera_light"
LOGS_API_BASE = "https://apigatewayiseek.intemotech.com/vision_logic/logs/notify/filter"
LOGS_IMAGE_API = "https://apigatewayiseek.intemotech.com/vision_logic/logs/notify/image"


class CameraInfo(BaseModel):
    """Camera information from Camera Light API."""

    owner: str
    cam_id: str
    cam_name: str
    jujia_name: str
    has_local_folder: bool


class OwnerInfo(BaseModel):
    """Owner information."""

    owner: str
    camera_count: int
    is_default: bool = False


class CamerasResponse(BaseModel):
    """Response for cameras list endpoint."""

    cameras: List[CameraInfo]
    owners: List[OwnerInfo]


class MapLogsRequest(BaseModel):
    """Request body for map-logs endpoint."""

    owner: str
    camera_id: str
    jujia_name: str
    start_time: str
    end_time: str


class BatchMapLogsRequest(BaseModel):
    """Request body for batch map-logs endpoint."""

    owners: List[str]
    camera_ids: List[str]  # List of cam_ids to filter results
    start_time: str
    end_time: str


class MatchedFile(BaseModel):
    """Information about a matched video file."""

    filename: str
    path: str
    size_mb: float
    log_count: int
    time_range: str


class CameraMatchedFiles(BaseModel):
    """Matched files for a single camera."""

    camera_name: str
    jujia_name: str
    total_logs: int
    matched_files_count: int
    total_size_mb: float
    matched_files: List[MatchedFile]


class BatchMapLogsResponse(BaseModel):
    """Response for batch map-logs endpoint."""

    total_logs: int
    total_matched_files: int
    total_size_mb: float
    cameras: List[CameraMatchedFiles]


class MapLogsResponse(BaseModel):
    """Response for map-logs endpoint."""

    total_logs: int
    matched_files_count: int
    total_size_mb: float
    matched_files: List[MatchedFile]


def extract_jujia_name(url: str) -> Optional[str]:
    """Extract jujia folder name from RTSP URL.

    Args:
        url: RTSP URL like rtsp://192.168.53.254:8555/jujia_A1

    Returns:
        Extracted jujia name like 'jujia_A1' or None if not found.
    """
    match = re.search(r"/(jujia_[A-Za-z0-9_]+)$", url)
    return match.group(1) if match else None


def parse_filename_time(filename: str) -> Optional[datetime]:
    """Parse timestamp from video filename.

    Args:
        filename: Filename like '2026-01-14_16-00-00.ts'

    Returns:
        Parsed datetime or None if parsing fails.
    """
    try:
        # Remove extension and parse
        name = os.path.splitext(filename)[0]
        return datetime.strptime(name, "%Y-%m-%d_%H-%M-%S")
    except ValueError:
        return None


def find_file_for_timestamp(
    timestamp: datetime, files_dict: dict, file_duration_minutes: int = 5
) -> Optional[str]:
    """Find the video file that contains a given timestamp.

    Uses smart matching: finds the file whose start time is closest to
    (but not after) the timestamp, within a reasonable window.

    Args:
        timestamp: The log timestamp to find.
        files_dict: Dict mapping filenames to their start times.
        file_duration_minutes: Maximum duration to consider (default 5).

    Returns:
        Filename that contains the timestamp, or None.
    """
    if not files_dict:
        return None

    # Sort files by start time
    sorted_files = sorted(files_dict.items(), key=lambda x: x[1])

    # Find the file where timestamp falls between this file's start and next file's start
    for i, (filename, file_start) in enumerate(sorted_files):
        # Get next file's start time (or use max duration if last file)
        if i + 1 < len(sorted_files):
            next_start = sorted_files[i + 1][1]
        else:
            next_start = file_start + timedelta(minutes=file_duration_minutes)

        if file_start <= timestamp < next_start:
            return filename

    return None


def create_log_mapper_router() -> APIRouter:
    """Create the log mapper API router.

    Returns:
        Configured APIRouter for log mapper endpoints.
    """
    router = APIRouter(prefix="/log-mapper", tags=["log-mapper"])

    @router.get("/cameras", response_model=CamerasResponse)
    async def list_cameras(request: Request):
        """Fetch cameras from Camera Light API and check local folder availability."""
        config = get_config()
        data_path = config.data_path

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(CAMERA_LIGHT_API)
                response.raise_for_status()
                data = response.json()
        except httpx.RequestError as e:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to connect to Camera Light API: {str(e)}",
            )
        except httpx.HTTPStatusError as e:
            raise HTTPException(
                status_code=502,
                detail=f"Camera Light API returned error: {e.response.status_code}",
            )

        cameras = []
        owner_counts = {}  # owner -> count

        for cam in data.get("data", []):
            url = cam.get("url", "")
            jujia_name = extract_jujia_name(url)

            if not jujia_name:
                continue

            # Check if local folder exists
            local_folder = os.path.join(data_path, jujia_name)
            has_local_folder = os.path.isdir(local_folder)

            owner = cam.get("owner", "")
            owner_counts[owner] = owner_counts.get(owner, 0) + 1

            cameras.append(
                CameraInfo(
                    owner=owner,
                    cam_id=str(cam.get("cam_id", "")),
                    cam_name=cam.get("cam_name", ""),
                    jujia_name=jujia_name,
                    has_local_folder=has_local_folder,
                )
            )

        # Build owners list with default selection
        DEFAULT_OWNER = "hFCJR2Xs4qP7CZ3GvToBfudk8KH2"
        owners = [
            OwnerInfo(
                owner=owner,
                camera_count=count,
                is_default=(owner == DEFAULT_OWNER)
            )
            for owner, count in sorted(owner_counts.items(), key=lambda x: -x[1])
        ]

        return CamerasResponse(cameras=cameras, owners=owners)

    @router.post("/map-logs", response_model=MapLogsResponse)
    async def map_logs(request: Request, req: MapLogsRequest):
        """Query logs and map them to local video files."""
        config = get_config()
        data_path = config.data_path

        # Build local folder path
        local_folder = os.path.join(data_path, req.jujia_name)
        if not os.path.isdir(local_folder):
            raise HTTPException(
                status_code=404,
                detail=f"Local folder not found: {req.jujia_name}",
            )

        # Query logs from Logs API (POST request)
        logs_payload = {
            "owner": req.owner,
            "camera_id": req.camera_id,
            "start_time": req.start_time,
            "end_time": req.end_time,
            "page": 1,
            "per_page": 10000,  # Get all logs
        }

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(LOGS_API_BASE, json=logs_payload)
                response.raise_for_status()
                logs_data = response.json()
        except httpx.RequestError as e:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to connect to Logs API: {str(e)}",
            )
        except httpx.HTTPStatusError as e:
            raise HTTPException(
                status_code=502,
                detail=f"Logs API returned error: {e.response.status_code}",
            )

        logs = logs_data.get("logs", [])
        total_logs = len(logs)

        # Parse start/end time for filtering local files
        try:
            start_dt = datetime.fromisoformat(req.start_time.replace("Z", "+00:00"))
            end_dt = datetime.fromisoformat(req.end_time.replace("Z", "+00:00"))
            # Remove timezone info for comparison
            start_dt = start_dt.replace(tzinfo=None)
            end_dt = end_dt.replace(tzinfo=None)
        except ValueError as e:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid time format: {str(e)}",
            )

        # Scan local .ts files and build time index
        files_dict = {}
        for filename in os.listdir(local_folder):
            if filename.endswith(".ts"):
                file_time = parse_filename_time(filename)
                if file_time:
                    files_dict[filename] = file_time

        # Map each log timestamp to a file
        file_log_counts = {}  # filename -> count of logs
        for log in logs:
            log_time_str = log.get("timestamp") or log.get("created_at") or log.get("time")
            if not log_time_str:
                continue

            try:
                log_time = datetime.fromisoformat(log_time_str.replace("Z", "+00:00"))
                log_time = log_time.replace(tzinfo=None)
            except ValueError:
                continue

            matched_file = find_file_for_timestamp(log_time, files_dict)
            if matched_file:
                file_log_counts[matched_file] = file_log_counts.get(matched_file, 0) + 1

        # Build response with matched files info
        matched_files = []
        total_size_mb = 0.0

        # Sort all files to determine actual time ranges
        sorted_files = sorted(files_dict.items(), key=lambda x: x[1])
        file_index = {fn: i for i, (fn, _) in enumerate(sorted_files)}

        for filename in sorted(file_log_counts.keys()):
            file_path = os.path.join(local_folder, filename)
            file_size = os.path.getsize(file_path)
            size_mb = file_size / (1024 * 1024)
            total_size_mb += size_mb

            file_start = files_dict[filename]
            # Use next file's start time as end, or +5 min if last file
            idx = file_index.get(filename, -1)
            if idx >= 0 and idx + 1 < len(sorted_files):
                file_end = sorted_files[idx + 1][1]
            else:
                file_end = file_start + timedelta(minutes=5)
            time_range = f"{file_start.strftime('%H:%M:%S')} ~ {file_end.strftime('%H:%M:%S')}"

            matched_files.append(
                MatchedFile(
                    filename=filename,
                    path=file_path,
                    size_mb=round(size_mb, 2),
                    log_count=file_log_counts[filename],
                    time_range=time_range,
                )
            )

        return MapLogsResponse(
            total_logs=total_logs,
            matched_files_count=len(matched_files),
            total_size_mb=round(total_size_mb, 2),
            matched_files=matched_files,
        )

    @router.post("/map-logs-batch", response_model=BatchMapLogsResponse)
    async def map_logs_batch(request: Request, req: BatchMapLogsRequest):
        """Query logs for multiple cameras using owner-based querying.

        This endpoint queries logs once per owner (instead of once per camera),
        then matches logs to the selected cameras based on camera_id.
        """
        config = get_config()
        data_path = config.data_path

        # First, get camera info to build cam_id -> jujia_name mapping
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(CAMERA_LIGHT_API)
                response.raise_for_status()
                camera_data = response.json()
        except (httpx.RequestError, httpx.HTTPStatusError) as e:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to fetch camera info: {str(e)}",
            )

        # Build camera lookup: cam_id -> {jujia_name, cam_name, owner}
        camera_lookup = {}
        for cam in camera_data.get("data", []):
            url = cam.get("url", "")
            jujia_name = extract_jujia_name(url)
            if jujia_name:
                cam_id = str(cam.get("cam_id", ""))
                camera_lookup[cam_id] = {
                    "jujia_name": jujia_name,
                    "cam_name": cam.get("cam_name", ""),
                    "owner": cam.get("owner", ""),
                }

        # Filter to only requested cameras
        selected_cameras = {
            cam_id: info
            for cam_id, info in camera_lookup.items()
            if cam_id in req.camera_ids
        }

        if not selected_cameras:
            raise HTTPException(
                status_code=400,
                detail="No valid cameras selected",
            )

        # Query logs once per owner
        all_logs = []
        for owner in req.owners:
            logs_payload = {
                "owner": owner,
                "start_time": req.start_time,
                "end_time": req.end_time,
                "page": 1,
                "per_page": 10000,
            }

            try:
                async with httpx.AsyncClient(timeout=30.0) as client:
                    response = await client.post(LOGS_API_BASE, json=logs_payload)
                    response.raise_for_status()
                    logs_data = response.json()
                    all_logs.extend(logs_data.get("logs", []))
            except (httpx.RequestError, httpx.HTTPStatusError):
                continue  # Skip failed owner queries

        # Group logs by camera_id
        logs_by_camera = {}
        for log in all_logs:
            cam_id = str(log.get("camera_id", ""))
            if cam_id in selected_cameras:
                if cam_id not in logs_by_camera:
                    logs_by_camera[cam_id] = []
                logs_by_camera[cam_id].append(log)

        # Process each camera
        camera_results = []
        total_logs = 0
        total_matched_files = 0
        total_size_mb = 0.0

        for cam_id, cam_info in selected_cameras.items():
            jujia_name = cam_info["jujia_name"]
            cam_name = cam_info["cam_name"]
            local_folder = os.path.join(data_path, jujia_name)

            if not os.path.isdir(local_folder):
                continue

            # Get logs for this camera
            cam_logs = logs_by_camera.get(cam_id, [])
            cam_total_logs = len(cam_logs)
            total_logs += cam_total_logs

            # Scan local .ts files
            files_dict = {}
            for filename in os.listdir(local_folder):
                if filename.endswith(".ts"):
                    file_time = parse_filename_time(filename)
                    if file_time:
                        files_dict[filename] = file_time

            # Map logs to files
            file_log_counts = {}
            for log in cam_logs:
                log_time_str = log.get("timestamp") or log.get("created_at") or log.get("time")
                if not log_time_str:
                    continue

                try:
                    log_time = datetime.fromisoformat(log_time_str.replace("Z", "+00:00"))
                    log_time = log_time.replace(tzinfo=None)
                except ValueError:
                    continue

                matched_file = find_file_for_timestamp(log_time, files_dict)
                if matched_file:
                    file_log_counts[matched_file] = file_log_counts.get(matched_file, 0) + 1

            # Build matched files list
            matched_files = []
            cam_size_mb = 0.0

            # Sort all files to determine actual time ranges
            sorted_files = sorted(files_dict.items(), key=lambda x: x[1])
            file_index = {fn: i for i, (fn, _) in enumerate(sorted_files)}

            for filename in sorted(file_log_counts.keys()):
                file_path = os.path.join(local_folder, filename)
                file_size = os.path.getsize(file_path)
                size_mb = file_size / (1024 * 1024)
                cam_size_mb += size_mb

                file_start = files_dict[filename]
                # Use next file's start time as end, or +5 min if last file
                idx = file_index.get(filename, -1)
                if idx >= 0 and idx + 1 < len(sorted_files):
                    file_end = sorted_files[idx + 1][1]
                else:
                    file_end = file_start + timedelta(minutes=5)
                time_range = f"{file_start.strftime('%H:%M:%S')} ~ {file_end.strftime('%H:%M:%S')}"

                matched_files.append(
                    MatchedFile(
                        filename=filename,
                        path=file_path,
                        size_mb=round(size_mb, 2),
                        log_count=file_log_counts[filename],
                        time_range=time_range,
                    )
                )

            if matched_files or cam_total_logs > 0:
                total_matched_files += len(matched_files)
                total_size_mb += cam_size_mb

                camera_results.append(
                    CameraMatchedFiles(
                        camera_name=cam_name,
                        jujia_name=jujia_name,
                        total_logs=cam_total_logs,
                        matched_files_count=len(matched_files),
                        total_size_mb=round(cam_size_mb, 2),
                        matched_files=matched_files,
                    )
                )

        return BatchMapLogsResponse(
            total_logs=total_logs,
            total_matched_files=total_matched_files,
            total_size_mb=round(total_size_mb, 2),
            cameras=camera_results,
        )

    @router.post("/download-batch")
    async def download_files_batch(request: Request, req: BatchMapLogsRequest):
        """Download matched video files from multiple cameras as a single ZIP archive.

        Files are organized by camera folder inside the ZIP.
        """
        import shutil
        import tempfile

        config = get_config()
        data_path = config.data_path

        # First, get camera info to build cam_id -> jujia_name mapping
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(CAMERA_LIGHT_API)
                response.raise_for_status()
                camera_data = response.json()
        except (httpx.RequestError, httpx.HTTPStatusError) as e:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to fetch camera info: {str(e)}",
            )

        # Build camera lookup
        camera_lookup = {}
        for cam in camera_data.get("data", []):
            url = cam.get("url", "")
            jujia_name = extract_jujia_name(url)
            if jujia_name:
                cam_id = str(cam.get("cam_id", ""))
                camera_lookup[cam_id] = {
                    "jujia_name": jujia_name,
                    "cam_name": cam.get("cam_name", ""),
                }

        # Filter to only requested cameras
        selected_cameras = {
            cam_id: info
            for cam_id, info in camera_lookup.items()
            if cam_id in req.camera_ids
        }

        if not selected_cameras:
            raise HTTPException(status_code=400, detail="No valid cameras selected")

        # Query logs once per owner
        all_logs = []
        for owner in req.owners:
            logs_payload = {
                "owner": owner,
                "start_time": req.start_time,
                "end_time": req.end_time,
                "page": 1,
                "per_page": 1000000,
            }

            try:
                async with httpx.AsyncClient(timeout=60.0) as client:
                    response = await client.post(LOGS_API_BASE, json=logs_payload)
                    response.raise_for_status()
                    logs_data = response.json()
                    all_logs.extend(logs_data.get("logs", []))
            except (httpx.RequestError, httpx.HTTPStatusError):
                continue

        # Group logs by camera_id
        logs_by_camera = {}
        for log in all_logs:
            cam_id = str(log.get("camera_id", ""))
            if cam_id in selected_cameras:
                if cam_id not in logs_by_camera:
                    logs_by_camera[cam_id] = []
                logs_by_camera[cam_id].append(log)

        # Create temp directory for collecting files
        temp_dir = tempfile.mkdtemp(prefix="log_mapper_")

        try:
            total_files = 0

            # Process each camera and copy matched files
            for cam_id, cam_info in selected_cameras.items():
                jujia_name = cam_info["jujia_name"]
                local_folder = os.path.join(data_path, jujia_name)

                if not os.path.isdir(local_folder):
                    continue

                cam_logs = logs_by_camera.get(cam_id, [])
                if not cam_logs:
                    continue

                # Scan local .ts files
                files_dict = {}
                for filename in os.listdir(local_folder):
                    if filename.endswith(".ts"):
                        file_time = parse_filename_time(filename)
                        if file_time:
                            files_dict[filename] = file_time

                # Find matched files
                matched_files = set()
                for log in cam_logs:
                    log_time_str = log.get("timestamp") or log.get("created_at") or log.get("time")
                    if not log_time_str:
                        continue

                    try:
                        log_time = datetime.fromisoformat(log_time_str.replace("Z", "+00:00"))
                        log_time = log_time.replace(tzinfo=None)
                    except ValueError:
                        continue

                    matched_file = find_file_for_timestamp(log_time, files_dict)
                    if matched_file:
                        matched_files.add(matched_file)

                if matched_files:
                    # Create camera subfolder in temp dir
                    cam_temp_folder = os.path.join(temp_dir, jujia_name)
                    os.makedirs(cam_temp_folder, exist_ok=True)

                    # Copy matched files
                    for filename in matched_files:
                        src_path = os.path.join(local_folder, filename)
                        dst_path = os.path.join(cam_temp_folder, filename)
                        if os.path.exists(src_path):
                            shutil.copy2(src_path, dst_path)
                            total_files += 1

            if total_files == 0:
                raise HTTPException(status_code=404, detail="No matching files found")

            # Create ZIP from temp directory
            zip_buffer = io.BytesIO()
            with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
                for root, dirs, files in os.walk(temp_dir):
                    for file in files:
                        file_path = os.path.join(root, file)
                        arcname = os.path.relpath(file_path, temp_dir)
                        zf.write(file_path, arcname)

            zip_buffer.seek(0)

            # Generate download filename
            date_str = req.start_time[:10]
            if len(selected_cameras) == 1:
                cam_name = list(selected_cameras.values())[0]["jujia_name"]
                download_name = f"{cam_name}_{date_str}_logs.zip"
            else:
                download_name = f"logs_{date_str}_{len(selected_cameras)}cameras.zip"

            return StreamingResponse(
                zip_buffer,
                media_type="application/zip",
                headers={
                    "Content-Disposition": f'attachment; filename="{download_name}"'
                },
            )

        finally:
            # Clean up temp directory
            shutil.rmtree(temp_dir, ignore_errors=True)

    @router.get("/download-video")
    async def download_video(jujia_name: str, filename: str):
        """Download a specific video file."""
        config = get_config()
        data_path = config.data_path

        # Validate filename to prevent path traversal
        if ".." in filename or "/" in filename or "\\" in filename:
            raise HTTPException(status_code=400, detail="Invalid filename")

        file_path = os.path.join(data_path, jujia_name, filename)

        if not os.path.exists(file_path):
            raise HTTPException(status_code=404, detail="Video file not found")

        def iterfile():
            with open(file_path, "rb") as f:
                while chunk := f.read(1024 * 1024):  # 1MB chunks
                    yield chunk

        return StreamingResponse(
            iterfile(),
            media_type="video/mp2t",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Content-Length": str(os.path.getsize(file_path)),
            },
        )

    @router.get("/download-frame")
    async def download_frame(jujia_name: str, filename: str, timestamp: str):
        """Extract and download multiple frames from video around the timestamp.

        Extracts 5 frames (2 seconds before, target, 2 seconds after) and
        packages them as a ZIP file for download.

        Args:
            jujia_name: Camera folder name
            filename: Video filename
            timestamp: Log timestamp in ISO format (e.g., 2026-01-19T12:01:24)
        """
        import logging
        import shutil
        import subprocess
        import tempfile

        logger = logging.getLogger(__name__)

        config = get_config()
        data_path = config.data_path

        # Validate filename
        if ".." in filename or "/" in filename or "\\" in filename:
            raise HTTPException(status_code=400, detail="Invalid filename")

        video_path = os.path.join(data_path, jujia_name, filename)

        if not os.path.exists(video_path):
            raise HTTPException(status_code=404, detail="Video file not found")

        # Get actual video duration using ffprobe
        try:
            probe_cmd = [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                video_path
            ]
            probe_result = subprocess.run(probe_cmd, capture_output=True, timeout=10)
            video_duration = float(probe_result.stdout.decode().strip()) if probe_result.returncode == 0 else 300.0
        except Exception:
            video_duration = 300.0  # Default to 5 minutes if probe fails

        # Parse the log timestamp and video start time
        try:
            log_time = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            log_time = log_time.replace(tzinfo=None)

            # Parse video start time from filename (e.g., 2026-01-19_12-00-00.ts)
            video_start = parse_filename_time(filename)
            if not video_start:
                raise HTTPException(status_code=400, detail="Cannot parse video filename")

            # Calculate offset in seconds
            target_offset = (log_time - video_start).total_seconds()

            logger.info(f"Frame extraction: log_time={log_time}, video_start={video_start}, offset={target_offset}s, duration={video_duration}s")

        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"Invalid timestamp: {str(e)}")

        # Create temp directory for frames
        temp_dir = tempfile.mkdtemp(prefix="frames_")

        try:
            # Extract 5 frames: -2s, -1s, 0s, +1s, +2s from target
            frame_offsets = [-2, -1, 0, 1, 2]
            extracted_frames = []

            for delta in frame_offsets:
                offset_seconds = target_offset + delta

                # Clamp to valid range
                if offset_seconds < 0:
                    offset_seconds = 0
                elif offset_seconds >= video_duration:
                    offset_seconds = max(0, video_duration - 1)

                # Calculate actual time for this frame
                frame_time = video_start + timedelta(seconds=offset_seconds)
                time_str = frame_time.strftime("%H%M%S")

                # Frame filename with relative offset indicator
                if delta < 0:
                    frame_filename = f"{time_str}_({delta}s).jpg"
                elif delta > 0:
                    frame_filename = f"{time_str}_(+{delta}s).jpg"
                else:
                    frame_filename = f"{time_str}_(target).jpg"

                frame_path = os.path.join(temp_dir, frame_filename)

                # Extract frame using ffmpeg
                cmd = [
                    "ffmpeg",
                    "-i", video_path,
                    "-ss", str(offset_seconds),
                    "-frames:v", "1",
                    "-update", "1",
                    "-q:v", "2",
                    "-y",
                    frame_path,
                ]

                result = subprocess.run(cmd, capture_output=True, timeout=30)

                if result.returncode == 0 and os.path.exists(frame_path) and os.path.getsize(frame_path) > 0:
                    extracted_frames.append(frame_filename)
                else:
                    logger.warning(f"Failed to extract frame at offset {offset_seconds}s")

            if not extracted_frames:
                raise HTTPException(
                    status_code=500,
                    detail="Failed to extract any frames from video",
                )

            # Create ZIP file
            zip_buffer = io.BytesIO()
            with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
                for frame_file in extracted_frames:
                    frame_path = os.path.join(temp_dir, frame_file)
                    zf.write(frame_path, frame_file)

            zip_buffer.seek(0)

            # Generate ZIP filename
            date_str = log_time.strftime("%Y%m%d_%H%M%S")
            zip_filename = f"{jujia_name}_{date_str}_frames.zip"

            logger.info(f"Created frames ZIP with {len(extracted_frames)} frames")

            return StreamingResponse(
                zip_buffer,
                media_type="application/zip",
                headers={
                    "Content-Disposition": f'attachment; filename="{zip_filename}"',
                },
            )

        finally:
            # Clean up temp directory
            shutil.rmtree(temp_dir, ignore_errors=True)

    @router.get("/debug-frame-info")
    async def debug_frame_info(jujia_name: str, filename: str, timestamp: str):
        """Debug endpoint to check frame extraction parameters."""
        config = get_config()
        data_path = config.data_path

        video_path = os.path.join(data_path, jujia_name, filename)

        try:
            log_time = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            log_time = log_time.replace(tzinfo=None)
            video_start = parse_filename_time(filename)
            offset_seconds = (log_time - video_start).total_seconds() if video_start else None

            return {
                "jujia_name": jujia_name,
                "filename": filename,
                "timestamp": timestamp,
                "video_path": video_path,
                "video_exists": os.path.exists(video_path),
                "log_time_parsed": str(log_time),
                "video_start_parsed": str(video_start) if video_start else None,
                "offset_seconds": offset_seconds,
            }
        except Exception as e:
            return {"error": str(e)}

    @router.post("/logs/filter")
    async def proxy_logs_filter(request: Request):
        """Proxy endpoint for logs filter API to avoid CORS issues."""
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid JSON body")

        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(LOGS_API_BASE, json=body)
                response.raise_for_status()
                return response.json()
        except httpx.RequestError as e:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to connect to Logs API: {str(e)}",
            )
        except httpx.HTTPStatusError as e:
            raise HTTPException(
                status_code=502,
                detail=f"Logs API returned error: {e.response.status_code}",
            )

    @router.get("/logs/image")
    async def proxy_logs_image(key: str):
        """Proxy endpoint for logs image API to avoid CORS issues."""
        if not key:
            raise HTTPException(status_code=400, detail="Missing key parameter")

        try:
            async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
                response = await client.get(LOGS_IMAGE_API, params={"key": key})
                response.raise_for_status()

                # Return the image with appropriate content type
                content_type = response.headers.get("content-type", "image/jpeg")
                return StreamingResponse(
                    iter([response.content]),
                    media_type=content_type,
                    headers={
                        "Cache-Control": "public, max-age=3600",
                    },
                )
        except httpx.RequestError as e:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to fetch image: {str(e)}",
            )
        except httpx.HTTPStatusError as e:
            raise HTTPException(
                status_code=e.response.status_code,
                detail=f"Image API returned error: {e.response.status_code}",
            )

    return router
