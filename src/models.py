"""Pydantic models for the application."""
from datetime import datetime
from enum import Enum
from typing import Optional, List
from pydantic import BaseModel, Field


class TaskStatus(str, Enum):
    """Task status enumeration."""

    QUEUED = "queued"
    PROCESSING = "processing"
    MERGING = "merging"
    DONE = "done"
    NOT_FOUND = "not_found"
    FAILED = "failed"
    CANCELLED = "cancelled"


class CameraInfo(BaseModel):
    """Information about a camera folder."""

    name: str
    path: str
    file_count: int
    earliest_time: Optional[datetime] = None
    latest_time: Optional[datetime] = None


class CameraListResponse(BaseModel):
    """Response for camera list endpoint."""

    cameras: List[CameraInfo]


class TaskParams(BaseModel):
    """Parameters for creating a task."""

    start_time: datetime
    end_time: datetime
    confidence_threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    keyframe_interval: int = Field(default=10, ge=1, description="Extract every N keyframes")
    max_matches: int = Field(default=0, ge=0, description="Max matched files to find (0=unlimited)")


class TaskCreateRequest(BaseModel):
    """Request body for creating tasks."""

    cameras: List[str] = Field(..., min_length=1)
    start_time: datetime
    end_time: datetime
    confidence_threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    keyframe_interval: int = Field(default=10, ge=1, description="Extract every N keyframes")
    max_workers: int = Field(default=4, ge=1, le=100)
    max_matches: int = Field(default=0, ge=0, description="Max matched files per task (0=unlimited)")


class TaskProgress(BaseModel):
    """Task progress information."""

    processed_files: int = 0
    total_files: int = 0
    percentage: float = 0.0


class TaskResult(BaseModel):
    """Task result information."""

    matched_files: int = 0
    output_file: Optional[str] = None
    output_size_bytes: Optional[int] = None


class Task(BaseModel):
    """Task model."""

    id: str
    camera: str
    status: TaskStatus = TaskStatus.QUEUED
    progress: TaskProgress = Field(default_factory=TaskProgress)
    result: Optional[TaskResult] = None
    params: TaskParams
    error: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.now)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class TaskListResponse(BaseModel):
    """Response for task list endpoint."""

    tasks: List[Task]


class TaskCreateResponse(BaseModel):
    """Response for task creation."""

    tasks: List[Task]


class TaskCancelResponse(BaseModel):
    """Response for task cancellation."""

    id: str
    status: TaskStatus
    message: str


class ErrorResponse(BaseModel):
    """Error response."""

    error: str


class MessageResponse(BaseModel):
    """Generic message response."""

    message: str


class WebSocketMessage(BaseModel):
    """WebSocket message model."""

    type: str
    task_id: str
    status: Optional[TaskStatus] = None
    progress: Optional[TaskProgress] = None
    result: Optional[TaskResult] = None
    error: Optional[str] = None
