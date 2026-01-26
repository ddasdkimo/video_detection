"""CVAT Integration API for uploading frames to CVAT."""
import base64
import os
import shutil
import statistics
import subprocess
import tempfile
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Dict, List, Optional

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from src.config import get_config


# CVAT Configuration
CVAT_BASE_URL = "http://192.168.53.35:8080"
CVAT_USERNAME = "david"
CVAT_PASSWORD = "a123321a"

# Cache for auth token
_cvat_token: Optional[str] = None


class ProjectInfo(BaseModel):
    """CVAT project info."""
    id: int
    name: str
    tasks_count: int


class ProjectsResponse(BaseModel):
    """Response for projects list."""
    projects: List[ProjectInfo]


class ExtractFramesRequest(BaseModel):
    """Request to extract frames from video."""
    jujia_name: str
    filename: str
    timestamp: str


class FrameInfo(BaseModel):
    """Info about an extracted frame."""
    filename: str
    path: str
    timestamp: str


class ExtractFramesResponse(BaseModel):
    """Response for extract frames."""
    frames: List[FrameInfo]


class CreateTaskRequest(BaseModel):
    """Request to create CVAT task."""
    project_id: int
    task_name: str
    frames: List[FrameInfo]


class CreateTaskResponse(BaseModel):
    """Response for create task."""
    task_id: int
    task_url: str
    image_count: int


class LogItem(BaseModel):
    """A log item for categorization."""
    id: int
    time: str
    type: str
    jujia_name: str
    filename: Optional[str] = None


class AnalyzeCategoriesRequest(BaseModel):
    """Request to analyze log categories."""
    logs: List[LogItem]


class CategoryInfo(BaseModel):
    """Info about a category."""
    category_key: str
    jujia_name: str
    type: str
    log_count: int
    image_count: int
    logs: List[LogItem]


class AnalyzeCategoriesResponse(BaseModel):
    """Response for category analysis."""
    categories: List[CategoryInfo]
    total_logs: int
    total_images: int
    suggested_min: int
    suggested_max: int


class BatchCategoryItem(BaseModel):
    """A category item for batch upload."""
    category_key: str
    jujia_name: str
    type: str
    logs: List[LogItem]
    sample_count: Optional[int] = None  # If set, sample this many logs


class CreateBatchTasksRequest(BaseModel):
    """Request to create multiple CVAT tasks."""
    project_id: int
    task_prefix: str
    categories: List[BatchCategoryItem]


class BatchTaskResult(BaseModel):
    """Result for a single task in batch."""
    category_key: str
    task_id: Optional[int] = None
    task_url: Optional[str] = None
    image_count: int
    success: bool
    error: Optional[str] = None


class CreateBatchTasksResponse(BaseModel):
    """Response for batch task creation."""
    results: List[BatchTaskResult]
    total_tasks: int
    successful_tasks: int
    total_images: int


async def get_cvat_token() -> str:
    """Get CVAT auth token, caching it for reuse."""
    global _cvat_token

    if _cvat_token:
        return _cvat_token

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{CVAT_BASE_URL}/api/auth/login",
                json={"username": CVAT_USERNAME, "password": CVAT_PASSWORD},
            )
            response.raise_for_status()
            data = response.json()
            _cvat_token = data.get("key")
            return _cvat_token
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Failed to authenticate with CVAT: {str(e)}")


def parse_filename_time(filename: str) -> Optional[datetime]:
    """Parse timestamp from video filename."""
    try:
        name = os.path.splitext(filename)[0]
        return datetime.strptime(name, "%Y-%m-%d_%H-%M-%S")
    except ValueError:
        return None


def create_cvat_router() -> APIRouter:
    """Create the CVAT API router."""
    router = APIRouter(prefix="/cvat", tags=["cvat"])

    @router.get("/projects", response_model=ProjectsResponse)
    async def list_projects():
        """List available CVAT projects."""
        token = await get_cvat_token()

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(
                    f"{CVAT_BASE_URL}/api/projects",
                    headers={"Authorization": f"Token {token}"},
                    params={"page_size": 100},
                )
                response.raise_for_status()
                data = response.json()

                projects = []
                for p in data.get("results", []):
                    projects.append(ProjectInfo(
                        id=p["id"],
                        name=p["name"],
                        tasks_count=p.get("tasks", {}).get("count", 0),
                    ))

                return ProjectsResponse(projects=projects)

        except httpx.HTTPStatusError as e:
            raise HTTPException(status_code=502, detail=f"CVAT API error: {e.response.status_code}")
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"Failed to fetch projects: {str(e)}")

    @router.post("/extract-frames", response_model=ExtractFramesResponse)
    async def extract_frames(req: ExtractFramesRequest):
        """Extract 5 frames from video around the timestamp."""
        config = get_config()
        data_path = config.data_path

        # Validate filename
        if ".." in req.filename or "/" in req.filename or "\\" in req.filename:
            raise HTTPException(status_code=400, detail="Invalid filename")

        video_path = os.path.join(data_path, req.jujia_name, req.filename)

        if not os.path.exists(video_path):
            raise HTTPException(status_code=404, detail="Video file not found")

        # Get video duration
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
            video_duration = 300.0

        # Parse timestamps
        try:
            log_time = datetime.fromisoformat(req.timestamp.replace("Z", "+00:00"))
            log_time = log_time.replace(tzinfo=None)

            video_start = parse_filename_time(req.filename)
            if not video_start:
                raise HTTPException(status_code=400, detail="Cannot parse video filename")

            target_offset = (log_time - video_start).total_seconds()
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"Invalid timestamp: {str(e)}")

        # Create temp directory for frames
        temp_dir = tempfile.mkdtemp(prefix="cvat_frames_")

        try:
            # Extract 5 frames: -2s, -1s, 0s, +1s, +2s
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
                time_str = frame_time.strftime("%Y%m%d_%H%M%S")

                # Generate unique filename
                frame_filename = f"{req.jujia_name}_{time_str}_{delta:+d}s.jpg"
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
                    extracted_frames.append(FrameInfo(
                        filename=frame_filename,
                        path=frame_path,
                        timestamp=frame_time.isoformat(),
                    ))

            if not extracted_frames:
                shutil.rmtree(temp_dir, ignore_errors=True)
                raise HTTPException(status_code=500, detail="Failed to extract any frames")

            return ExtractFramesResponse(frames=extracted_frames)

        except HTTPException:
            shutil.rmtree(temp_dir, ignore_errors=True)
            raise
        except Exception as e:
            shutil.rmtree(temp_dir, ignore_errors=True)
            raise HTTPException(status_code=500, detail=f"Failed to extract frames: {str(e)}")

    @router.post("/create-task", response_model=CreateTaskResponse)
    async def create_task(req: CreateTaskRequest):
        """Create a CVAT task and upload frames."""
        token = await get_cvat_token()

        if not req.frames:
            raise HTTPException(status_code=400, detail="No frames to upload")

        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                # Step 1: Create the task
                task_data = {
                    "name": req.task_name,
                    "project_id": req.project_id,
                }

                response = await client.post(
                    f"{CVAT_BASE_URL}/api/tasks",
                    headers={"Authorization": f"Token {token}"},
                    json=task_data,
                )
                response.raise_for_status()
                task_info = response.json()
                task_id = task_info["id"]

                # Step 2: Upload images to the task
                # Prepare multipart form data with images
                # CVAT expects field names like client_files[0], client_files[1], etc.
                files = []
                temp_dirs_to_cleanup = set()

                for i, frame in enumerate(req.frames):
                    if os.path.exists(frame.path):
                        temp_dirs_to_cleanup.add(os.path.dirname(frame.path))
                        with open(frame.path, "rb") as f:
                            file_content = f.read()
                        files.append(
                            (f"client_files[{i}]", (frame.filename, file_content, "image/jpeg"))
                        )

                if not files:
                    raise HTTPException(status_code=400, detail="No valid frame files found")

                # Upload files to task data
                upload_response = await client.post(
                    f"{CVAT_BASE_URL}/api/tasks/{task_id}/data",
                    headers={"Authorization": f"Token {token}"},
                    files=files,
                    data={"image_quality": 70},
                    timeout=300.0,
                )

                # Check for upload errors
                if upload_response.status_code >= 400:
                    raise HTTPException(
                        status_code=502,
                        detail=f"CVAT upload error: {upload_response.text[:200]}",
                    )

                # Cleanup temp directories
                for temp_dir in temp_dirs_to_cleanup:
                    shutil.rmtree(temp_dir, ignore_errors=True)

                return CreateTaskResponse(
                    task_id=task_id,
                    task_url=f"{CVAT_BASE_URL}/tasks/{task_id}",
                    image_count=len(files),
                )

        except httpx.HTTPStatusError as e:
            raise HTTPException(
                status_code=502,
                detail=f"CVAT API error: {e.response.status_code} - {e.response.text[:200]}",
            )
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to create task: {str(e)}")

    @router.post("/analyze-categories", response_model=AnalyzeCategoriesResponse)
    async def analyze_categories(req: AnalyzeCategoriesRequest):
        """Analyze logs and group by type + jujia_name."""
        # Filter out logs with missing required fields
        valid_logs = [log for log in req.logs if log.jujia_name and log.filename and log.type]

        if not valid_logs:
            return AnalyzeCategoriesResponse(
                categories=[],
                total_logs=0,
                total_images=0,
                suggested_min=5,
                suggested_max=50,
            )

        # Group logs by category (type + jujia_name)
        category_map: Dict[str, List[LogItem]] = defaultdict(list)
        for log in valid_logs:
            key = f"{log.jujia_name}_{log.type}"
            category_map[key].append(log)

        # Build category info list
        categories = []
        image_counts = []
        for key, logs in category_map.items():
            # Parse jujia_name and type from key
            parts = key.split("_", 1)
            jujia_name = parts[0] if len(parts) > 0 else ""
            log_type = parts[1] if len(parts) > 1 else ""

            # Sort logs by time
            sorted_logs = sorted(logs, key=lambda x: x.time)
            image_count = len(sorted_logs) * 5  # 5 frames per log

            categories.append(CategoryInfo(
                category_key=key,
                jujia_name=jujia_name,
                type=log_type,
                log_count=len(sorted_logs),
                image_count=image_count,
                logs=sorted_logs,
            ))
            image_counts.append(image_count)

        # Sort categories by image count descending
        categories.sort(key=lambda x: x.image_count, reverse=True)

        # Calculate suggested min/max (median after removing outliers)
        suggested_min = 5
        suggested_max = 50

        if len(image_counts) >= 3:
            # Remove min and max (outliers)
            sorted_counts = sorted(image_counts)
            trimmed = sorted_counts[1:-1]  # Remove first and last
            if trimmed:
                median_val = statistics.median(trimmed)
                suggested_min = max(5, int(median_val * 0.2))  # 20% of median
                suggested_max = max(suggested_min + 10, int(median_val * 1.5))  # 150% of median
        elif image_counts:
            median_val = statistics.median(image_counts)
            suggested_min = max(5, int(median_val * 0.2))
            suggested_max = max(suggested_min + 10, int(median_val * 1.5))

        return AnalyzeCategoriesResponse(
            categories=categories,
            total_logs=len(valid_logs),
            total_images=len(valid_logs) * 5,
            suggested_min=suggested_min,
            suggested_max=suggested_max,
        )

    @router.post("/create-batch-tasks", response_model=CreateBatchTasksResponse)
    async def create_batch_tasks(req: CreateBatchTasksRequest):
        """Create multiple CVAT tasks for categorized logs."""
        token = await get_cvat_token()
        config = get_config()
        data_path = config.data_path

        results = []
        total_images = 0

        for category in req.categories:
            logs_to_process = category.logs

            # If sample_count is set, sample evenly
            if category.sample_count and category.sample_count < len(logs_to_process):
                # Sort by time and sample evenly
                sorted_logs = sorted(logs_to_process, key=lambda x: x.time)
                step = len(sorted_logs) / category.sample_count
                sampled_logs = []
                for i in range(category.sample_count):
                    idx = int(i * step)
                    sampled_logs.append(sorted_logs[idx])
                logs_to_process = sampled_logs

            # Extract frames for all logs in this category
            all_frames = []
            temp_dirs = set()

            for log in logs_to_process:
                try:
                    # Skip logs without filename
                    if not log.filename:
                        continue

                    # Validate filename
                    if ".." in log.filename or "/" in log.filename or "\\" in log.filename:
                        continue

                    video_path = os.path.join(data_path, log.jujia_name, log.filename)
                    if not os.path.exists(video_path):
                        continue

                    # Get video duration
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
                        video_duration = 300.0

                    # Parse timestamps
                    log_time = datetime.fromisoformat(log.time.replace("Z", "+00:00"))
                    log_time = log_time.replace(tzinfo=None)

                    video_start = parse_filename_time(log.filename)
                    if not video_start:
                        continue

                    target_offset = (log_time - video_start).total_seconds()

                    # Create temp directory for frames
                    temp_dir = tempfile.mkdtemp(prefix="cvat_batch_")
                    temp_dirs.add(temp_dir)

                    # Extract 5 frames
                    frame_offsets = [-2, -1, 0, 1, 2]
                    for delta in frame_offsets:
                        offset_seconds = target_offset + delta
                        if offset_seconds < 0:
                            offset_seconds = 0
                        elif offset_seconds >= video_duration:
                            offset_seconds = max(0, video_duration - 1)

                        frame_time = video_start + timedelta(seconds=offset_seconds)
                        time_str = frame_time.strftime("%Y%m%d_%H%M%S")

                        frame_filename = f"{log.jujia_name}_{time_str}_{delta:+d}s.jpg"
                        frame_path = os.path.join(temp_dir, frame_filename)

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
                            all_frames.append(FrameInfo(
                                filename=frame_filename,
                                path=frame_path,
                                timestamp=frame_time.isoformat(),
                            ))

                except Exception as e:
                    continue

            # Create CVAT task if we have frames
            if not all_frames:
                results.append(BatchTaskResult(
                    category_key=category.category_key,
                    image_count=0,
                    success=False,
                    error="No frames extracted",
                ))
                # Cleanup temp dirs
                for td in temp_dirs:
                    shutil.rmtree(td, ignore_errors=True)
                continue

            # Create task and upload
            task_name = f"{req.task_prefix}{category.category_key}"

            try:
                async with httpx.AsyncClient(timeout=120.0) as client:
                    # Create task
                    task_data = {
                        "name": task_name,
                        "project_id": req.project_id,
                    }

                    response = await client.post(
                        f"{CVAT_BASE_URL}/api/tasks",
                        headers={"Authorization": f"Token {token}"},
                        json=task_data,
                    )
                    response.raise_for_status()
                    task_info = response.json()
                    task_id = task_info["id"]

                    # Upload images
                    files = []
                    for i, frame in enumerate(all_frames):
                        if os.path.exists(frame.path):
                            with open(frame.path, "rb") as f:
                                file_content = f.read()
                            files.append(
                                (f"client_files[{i}]", (frame.filename, file_content, "image/jpeg"))
                            )

                    if files:
                        upload_response = await client.post(
                            f"{CVAT_BASE_URL}/api/tasks/{task_id}/data",
                            headers={"Authorization": f"Token {token}"},
                            files=files,
                            data={"image_quality": 70},
                            timeout=300.0,
                        )

                        if upload_response.status_code >= 400:
                            raise Exception(f"Upload error: {upload_response.text[:100]}")

                    results.append(BatchTaskResult(
                        category_key=category.category_key,
                        task_id=task_id,
                        task_url=f"{CVAT_BASE_URL}/tasks/{task_id}",
                        image_count=len(files),
                        success=True,
                    ))
                    total_images += len(files)

            except Exception as e:
                results.append(BatchTaskResult(
                    category_key=category.category_key,
                    image_count=0,
                    success=False,
                    error=str(e)[:200],
                ))

            # Cleanup temp dirs
            for td in temp_dirs:
                shutil.rmtree(td, ignore_errors=True)

        successful = sum(1 for r in results if r.success)

        return CreateBatchTasksResponse(
            results=results,
            total_tasks=len(results),
            successful_tasks=successful,
            total_images=total_images,
        )

    return router
