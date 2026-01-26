"""API routes for the video detection service."""
import asyncio
import io
import os
import zipfile
from typing import Optional

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect, Request
from fastapi.responses import FileResponse, StreamingResponse

from src.models import (
    CameraListResponse,
    TaskCreateRequest,
    TaskCreateResponse,
    TaskListResponse,
    Task,
    TaskStatus,
    TaskParams,
    TaskCancelResponse,
    MessageResponse,
    ErrorResponse,
)
from src.scanner import Scanner
from src.worker import TaskManager, TaskWorker
from .websocket import WebSocketManager


def create_router() -> APIRouter:
    """Create the API router.

    Routes access components via request.app.state which is set up
    in the lifespan handler.

    Returns:
        Configured APIRouter.
    """
    router = APIRouter()

    # Camera endpoints
    @router.get("/cameras", response_model=CameraListResponse)
    async def list_cameras(request: Request):
        """List all camera folders."""
        scanner: Scanner = request.app.state.scanner
        cameras = scanner.scan_cameras()
        return CameraListResponse(cameras=cameras)

    # Task endpoints
    @router.post(
        "/tasks",
        response_model=TaskCreateResponse,
        status_code=201,
    )
    async def create_tasks(
        request: Request,
        task_request: TaskCreateRequest,
    ):
        """Create detection tasks for selected cameras."""
        task_manager: TaskManager = request.app.state.task_manager
        task_worker: TaskWorker = request.app.state.task_worker
        ws_manager: WebSocketManager = request.app.state.ws_manager

        tasks = []

        # Create semaphore to limit concurrent camera tasks
        semaphore = asyncio.Semaphore(task_request.max_workers)

        for camera_name in task_request.cameras:
            params = TaskParams(
                start_time=task_request.start_time,
                end_time=task_request.end_time,
                confidence_threshold=task_request.confidence_threshold,
                keyframe_interval=task_request.keyframe_interval,
                max_matches=task_request.max_matches,
            )

            task = task_manager.create_task(camera_name, params)
            tasks.append(task)

            # Schedule task processing with semaphore for concurrency control
            asyncio.create_task(
                _process_task_with_notifications(
                    task_worker,
                    task,
                    ws_manager,
                    semaphore,
                )
            )

        return TaskCreateResponse(tasks=tasks)

    @router.get("/tasks", response_model=TaskListResponse)
    async def list_tasks(request: Request, status: Optional[str] = None):
        """List all tasks."""
        task_manager: TaskManager = request.app.state.task_manager

        status_filter = None
        if status:
            try:
                status_filter = TaskStatus(status)
            except ValueError:
                pass

        tasks = task_manager.list_tasks(status=status_filter)
        return TaskListResponse(tasks=tasks)

    @router.get(
        "/tasks/{task_id}",
        response_model=Task,
        responses={404: {"model": ErrorResponse}},
    )
    async def get_task(request: Request, task_id: str):
        """Get a specific task."""
        task_manager: TaskManager = request.app.state.task_manager

        task = task_manager.get_task(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")
        return task

    @router.post(
        "/tasks/{task_id}/cancel",
        response_model=TaskCancelResponse,
        responses={
            404: {"model": ErrorResponse},
            400: {"model": ErrorResponse},
        },
    )
    async def cancel_task(request: Request, task_id: str):
        """Cancel a task."""
        task_manager: TaskManager = request.app.state.task_manager

        task = task_manager.get_task(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")

        success = task_manager.cancel_task(task_id)
        if not success:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot cancel task in status: {task.status}",
            )

        updated_task = task_manager.get_task(task_id)
        return TaskCancelResponse(
            id=task_id,
            status=updated_task.status,
            message="Task cancelled successfully",
        )

    @router.delete(
        "/tasks/{task_id}",
        response_model=MessageResponse,
        responses={404: {"model": ErrorResponse}},
    )
    async def delete_task(request: Request, task_id: str):
        """Delete a task."""
        task_manager: TaskManager = request.app.state.task_manager

        success = task_manager.delete_task(task_id)
        if not success:
            raise HTTPException(status_code=404, detail="Task not found")

        return MessageResponse(message="Task deleted successfully")

    @router.delete(
        "/tasks",
        response_model=MessageResponse,
    )
    async def delete_all_tasks(request: Request):
        """Delete all tasks."""
        task_manager: TaskManager = request.app.state.task_manager

        count = task_manager.delete_all_tasks()
        return MessageResponse(message=f"Deleted {count} tasks")

    @router.get(
        "/tasks/download-all",
        responses={404: {"model": ErrorResponse}},
    )
    async def download_all_tasks(request: Request):
        """Download all completed task outputs as a ZIP file."""
        task_manager: TaskManager = request.app.state.task_manager

        tasks = task_manager.get_completed_tasks_with_output()
        if not tasks:
            raise HTTPException(
                status_code=404,
                detail="No completed tasks with output files found",
            )

        # Create ZIP in memory
        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            for task in tasks:
                output_file = task.result.output_file
                if output_file and os.path.exists(output_file):
                    # Use camera name as prefix for easy identification
                    zip_filename = f"{task.camera}_{task.id}.mp4"
                    zf.write(output_file, zip_filename)

        zip_buffer.seek(0)

        return StreamingResponse(
            zip_buffer,
            media_type="application/zip",
            headers={
                "Content-Disposition": "attachment; filename=detection_results.zip"
            },
        )

    @router.get(
        "/tasks/{task_id}/download",
        responses={404: {"model": ErrorResponse}},
    )
    async def download_task_output(request: Request, task_id: str):
        """Download the output file for a completed task."""
        task_manager: TaskManager = request.app.state.task_manager

        task = task_manager.get_task(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")

        if task.status != TaskStatus.DONE or not task.result:
            raise HTTPException(
                status_code=404,
                detail="Output file not found or task not completed",
            )

        output_file = task.result.output_file
        if not output_file or not os.path.exists(output_file):
            raise HTTPException(
                status_code=404,
                detail="Output file not found",
            )

        return FileResponse(
            output_file,
            media_type="video/mp4",
            filename=f"{task.camera}_{task_id}.mp4",
        )

    # WebSocket endpoint
    @router.websocket("/ws/tasks")
    async def websocket_endpoint(websocket: WebSocket):
        """WebSocket endpoint for real-time task updates."""
        ws_manager: WebSocketManager = websocket.app.state.ws_manager

        await ws_manager.connect(websocket)
        try:
            while True:
                # Keep connection alive
                await websocket.receive_text()
        except WebSocketDisconnect:
            await ws_manager.disconnect(websocket)

    return router


async def _process_task_with_notifications(
    worker: TaskWorker,
    task: Task,
    ws_manager: WebSocketManager,
    semaphore: asyncio.Semaphore,
) -> None:
    """Process a task and send WebSocket notifications.

    Args:
        worker: TaskWorker instance.
        task: Task to process.
        ws_manager: WebSocketManager for notifications.
        semaphore: Semaphore to limit concurrent tasks.
    """
    # Set up progress callback
    async def progress_callback(task_id: str, task_data: dict):
        await ws_manager.send_task_update(task_id, task_data)

    # Use semaphore to limit concurrent camera tasks
    async with semaphore:
        # Store original callback and set new one
        original_callback = worker.progress_callback
        worker.progress_callback = progress_callback

        try:
            await worker.process_task(task)
        finally:
            worker.progress_callback = original_callback
