"""Tests for the API module."""
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch, AsyncMock
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.models import (
    Task,
    TaskStatus,
    TaskParams,
    TaskProgress,
    TaskResult,
    CameraInfo,
)


@pytest.fixture
def mock_scanner():
    """Create a mock scanner."""
    scanner = Mock()
    scanner.scan_cameras.return_value = [
        CameraInfo(
            name="camera_A1",
            path="/data/camera_A1",
            file_count=100,
            earliest_time=datetime(2026, 1, 6, 10, 0),
            latest_time=datetime(2026, 1, 6, 18, 0),
        ),
        CameraInfo(
            name="camera_A2",
            path="/data/camera_A2",
            file_count=50,
            earliest_time=datetime(2026, 1, 6, 10, 0),
            latest_time=datetime(2026, 1, 6, 15, 0),
        ),
    ]
    return scanner


@pytest.fixture
def mock_task_manager():
    """Create a mock task manager."""
    manager = Mock()
    manager.list_tasks.return_value = []
    return manager


@pytest.fixture
def mock_task_worker():
    """Create a mock task worker."""
    return Mock()


@pytest.fixture
def mock_ws_manager():
    """Create a mock WebSocket manager."""
    return Mock()


@pytest.fixture
def app(mock_scanner, mock_task_manager, mock_task_worker, mock_ws_manager):
    """Create a test FastAPI app with mocked dependencies."""
    from src.api.routes import create_router

    app = FastAPI()

    # Set up app.state with mocked dependencies
    app.state.scanner = mock_scanner
    app.state.task_manager = mock_task_manager
    app.state.task_worker = mock_task_worker
    app.state.ws_manager = mock_ws_manager

    router = create_router()
    app.include_router(router, prefix="/api")
    return app


@pytest.fixture
def client(app):
    """Create a test client."""
    return TestClient(app)


class TestCameraAPI:
    """Tests for camera-related endpoints."""

    def test_list_cameras(self, client, mock_scanner):
        """Test listing all cameras."""
        response = client.get("/api/cameras")

        assert response.status_code == 200
        data = response.json()
        assert "cameras" in data
        assert len(data["cameras"]) == 2
        assert data["cameras"][0]["name"] == "camera_A1"

    def test_list_cameras_empty(self, client, mock_scanner):
        """Test listing cameras when none exist."""
        mock_scanner.scan_cameras.return_value = []

        response = client.get("/api/cameras")

        assert response.status_code == 200
        assert response.json()["cameras"] == []


class TestTaskAPI:
    """Tests for task-related endpoints."""

    def test_create_tasks(self, client, mock_task_manager, mock_task_worker):
        """Test creating tasks."""
        from unittest.mock import AsyncMock

        mock_task_manager.create_task.return_value = Task(
            id="task_123",
            camera="camera_A1",
            status=TaskStatus.QUEUED,
            params=TaskParams(
                start_time=datetime(2026, 1, 6, 10, 0),
                end_time=datetime(2026, 1, 6, 12, 0),
            ),
        )
        # Mock the async process_task method
        mock_task_worker.process_task = AsyncMock()

        response = client.post(
            "/api/tasks",
            json={
                "cameras": ["camera_A1"],
                "start_time": "2026-01-06T10:00:00",
                "end_time": "2026-01-06T12:00:00",
                "confidence_threshold": 0.5,
                "sample_interval_sec": 2.0,
                "max_workers": 10,
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert "tasks" in data
        assert len(data["tasks"]) == 1

    def test_create_tasks_invalid_request(self, client):
        """Test creating tasks with invalid request."""
        response = client.post(
            "/api/tasks",
            json={
                "cameras": [],  # Empty cameras
                "start_time": "2026-01-06T10:00:00",
                "end_time": "2026-01-06T12:00:00",
            },
        )

        assert response.status_code == 422

    def test_list_tasks(self, client, mock_task_manager):
        """Test listing tasks."""
        mock_task_manager.list_tasks.return_value = [
            Task(
                id="task_123",
                camera="camera_A1",
                status=TaskStatus.PROCESSING,
                params=TaskParams(
                    start_time=datetime(2026, 1, 6, 10, 0),
                    end_time=datetime(2026, 1, 6, 12, 0),
                ),
                progress=TaskProgress(
                    processed_files=50, total_files=100, percentage=50.0
                ),
            )
        ]

        response = client.get("/api/tasks")

        assert response.status_code == 200
        data = response.json()
        assert len(data["tasks"]) == 1
        assert data["tasks"][0]["status"] == "processing"

    def test_list_tasks_filter_by_status(self, client, mock_task_manager):
        """Test filtering tasks by status."""
        response = client.get("/api/tasks?status=processing")

        assert response.status_code == 200
        mock_task_manager.list_tasks.assert_called()

    def test_get_task(self, client, mock_task_manager):
        """Test getting a specific task."""
        mock_task_manager.get_task.return_value = Task(
            id="task_123",
            camera="camera_A1",
            status=TaskStatus.DONE,
            params=TaskParams(
                start_time=datetime(2026, 1, 6, 10, 0),
                end_time=datetime(2026, 1, 6, 12, 0),
            ),
            result=TaskResult(
                matched_files=10,
                output_file="/output/task_123.mp4",
                output_size_bytes=1024000,
            ),
        )

        response = client.get("/api/tasks/task_123")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == "task_123"
        assert data["status"] == "done"

    def test_get_task_not_found(self, client, mock_task_manager):
        """Test getting a nonexistent task."""
        mock_task_manager.get_task.return_value = None

        response = client.get("/api/tasks/nonexistent")

        assert response.status_code == 404

    def test_cancel_task(self, client, mock_task_manager):
        """Test cancelling a task."""
        mock_task_manager.cancel_task.return_value = True
        mock_task_manager.get_task.return_value = Task(
            id="task_123",
            camera="camera_A1",
            status=TaskStatus.CANCELLED,
            params=TaskParams(
                start_time=datetime(2026, 1, 6, 10, 0),
                end_time=datetime(2026, 1, 6, 12, 0),
            ),
        )

        response = client.post("/api/tasks/task_123/cancel")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "cancelled"

    def test_cancel_task_not_found(self, client, mock_task_manager):
        """Test cancelling a nonexistent task."""
        mock_task_manager.get_task.return_value = None

        response = client.post("/api/tasks/nonexistent/cancel")

        assert response.status_code == 404

    def test_cancel_task_cannot_cancel(self, client, mock_task_manager):
        """Test cancelling a task that cannot be cancelled."""
        mock_task_manager.get_task.return_value = Task(
            id="task_123",
            camera="camera_A1",
            status=TaskStatus.DONE,
            params=TaskParams(
                start_time=datetime(2026, 1, 6, 10, 0),
                end_time=datetime(2026, 1, 6, 12, 0),
            ),
        )
        mock_task_manager.cancel_task.return_value = False

        response = client.post("/api/tasks/task_123/cancel")

        assert response.status_code == 400

    def test_delete_task(self, client, mock_task_manager):
        """Test deleting a task."""
        mock_task_manager.delete_task.return_value = True

        response = client.delete("/api/tasks/task_123")

        assert response.status_code == 200

    def test_delete_task_not_found(self, client, mock_task_manager):
        """Test deleting a nonexistent task."""
        mock_task_manager.delete_task.return_value = False

        response = client.delete("/api/tasks/nonexistent")

        assert response.status_code == 404

    def test_download_task_output(self, client, mock_task_manager, tmp_path):
        """Test downloading task output."""
        # Create a temporary file
        output_file = tmp_path / "task_123.mp4"
        output_file.write_bytes(b"fake video content")

        mock_task_manager.get_task.return_value = Task(
            id="task_123",
            camera="camera_A1",
            status=TaskStatus.DONE,
            params=TaskParams(
                start_time=datetime(2026, 1, 6, 10, 0),
                end_time=datetime(2026, 1, 6, 12, 0),
            ),
            result=TaskResult(
                matched_files=10,
                output_file=str(output_file),
                output_size_bytes=18,
            ),
        )

        response = client.get("/api/tasks/task_123/download")

        assert response.status_code == 200
        assert response.headers["content-type"] == "video/mp4"

    def test_download_task_not_done(self, client, mock_task_manager):
        """Test downloading from incomplete task."""
        mock_task_manager.get_task.return_value = Task(
            id="task_123",
            camera="camera_A1",
            status=TaskStatus.PROCESSING,
            params=TaskParams(
                start_time=datetime(2026, 1, 6, 10, 0),
                end_time=datetime(2026, 1, 6, 12, 0),
            ),
        )

        response = client.get("/api/tasks/task_123/download")

        assert response.status_code == 404


class TestAPIValidation:
    """Tests for API input validation."""

    def test_create_task_invalid_threshold(self, client):
        """Test that invalid confidence threshold is rejected."""
        response = client.post(
            "/api/tasks",
            json={
                "cameras": ["camera_A1"],
                "start_time": "2026-01-06T10:00:00",
                "end_time": "2026-01-06T12:00:00",
                "confidence_threshold": 1.5,  # Invalid: > 1.0
            },
        )

        assert response.status_code == 422

    def test_create_task_invalid_interval(self, client):
        """Test that invalid sample interval is rejected."""
        response = client.post(
            "/api/tasks",
            json={
                "cameras": ["camera_A1"],
                "start_time": "2026-01-06T10:00:00",
                "end_time": "2026-01-06T12:00:00",
                "sample_interval_sec": 0,  # Invalid: <= 0
            },
        )

        assert response.status_code == 422

    def test_create_task_invalid_datetime(self, client):
        """Test that invalid datetime format is rejected."""
        response = client.post(
            "/api/tasks",
            json={
                "cameras": ["camera_A1"],
                "start_time": "invalid-date",
                "end_time": "2026-01-06T12:00:00",
            },
        )

        assert response.status_code == 422
