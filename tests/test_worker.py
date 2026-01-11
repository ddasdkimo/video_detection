"""Tests for the worker module."""
from datetime import datetime
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch, AsyncMock, MagicMock
import pytest

from src.models import Task, TaskStatus, TaskParams, TaskProgress, TaskResult
from src.worker import TaskManager, TaskWorker


class TestTaskManager:
    """Tests for the TaskManager class."""

    def test_create_task(self):
        """Test creating a new task."""
        manager = TaskManager()
        params = TaskParams(
            start_time=datetime(2026, 1, 6, 10, 0),
            end_time=datetime(2026, 1, 6, 12, 0),
        )

        task = manager.create_task("camera_A1", params)

        assert task.camera == "camera_A1"
        assert task.status == TaskStatus.QUEUED
        assert task.params == params
        assert task.id.startswith("task_")

    def test_get_task(self):
        """Test getting a task by ID."""
        manager = TaskManager()
        params = TaskParams(
            start_time=datetime(2026, 1, 6, 10, 0),
            end_time=datetime(2026, 1, 6, 12, 0),
        )

        created = manager.create_task("camera_A1", params)
        retrieved = manager.get_task(created.id)

        assert retrieved == created

    def test_get_task_not_found(self):
        """Test getting a nonexistent task."""
        manager = TaskManager()
        assert manager.get_task("nonexistent") is None

    def test_list_tasks(self):
        """Test listing all tasks."""
        manager = TaskManager()
        params = TaskParams(
            start_time=datetime(2026, 1, 6, 10, 0),
            end_time=datetime(2026, 1, 6, 12, 0),
        )

        manager.create_task("camera_A1", params)
        manager.create_task("camera_A2", params)

        tasks = manager.list_tasks()
        assert len(tasks) == 2

    def test_list_tasks_filter_by_status(self):
        """Test filtering tasks by status."""
        manager = TaskManager()
        params = TaskParams(
            start_time=datetime(2026, 1, 6, 10, 0),
            end_time=datetime(2026, 1, 6, 12, 0),
        )

        task1 = manager.create_task("camera_A1", params)
        manager.create_task("camera_A2", params)

        manager.update_task_status(task1.id, TaskStatus.PROCESSING)

        queued = manager.list_tasks(status=TaskStatus.QUEUED)
        processing = manager.list_tasks(status=TaskStatus.PROCESSING)

        assert len(queued) == 1
        assert len(processing) == 1

    def test_update_task_status(self):
        """Test updating task status."""
        manager = TaskManager()
        params = TaskParams(
            start_time=datetime(2026, 1, 6, 10, 0),
            end_time=datetime(2026, 1, 6, 12, 0),
        )

        task = manager.create_task("camera_A1", params)
        manager.update_task_status(task.id, TaskStatus.PROCESSING)

        updated = manager.get_task(task.id)
        assert updated.status == TaskStatus.PROCESSING
        assert updated.started_at is not None

    def test_update_task_progress(self):
        """Test updating task progress."""
        manager = TaskManager()
        params = TaskParams(
            start_time=datetime(2026, 1, 6, 10, 0),
            end_time=datetime(2026, 1, 6, 12, 0),
        )

        task = manager.create_task("camera_A1", params)
        manager.update_task_progress(task.id, 50, 100)

        updated = manager.get_task(task.id)
        assert updated.progress.processed_files == 50
        assert updated.progress.total_files == 100
        assert updated.progress.percentage == 50.0

    def test_cancel_task_queued(self):
        """Test cancelling a queued task."""
        manager = TaskManager()
        params = TaskParams(
            start_time=datetime(2026, 1, 6, 10, 0),
            end_time=datetime(2026, 1, 6, 12, 0),
        )

        task = manager.create_task("camera_A1", params)
        result = manager.cancel_task(task.id)

        assert result is True
        assert manager.get_task(task.id).status == TaskStatus.CANCELLED

    def test_cancel_task_processing(self):
        """Test cancelling a processing task."""
        manager = TaskManager()
        params = TaskParams(
            start_time=datetime(2026, 1, 6, 10, 0),
            end_time=datetime(2026, 1, 6, 12, 0),
        )

        task = manager.create_task("camera_A1", params)
        manager.update_task_status(task.id, TaskStatus.PROCESSING)

        result = manager.cancel_task(task.id)

        assert result is True
        assert manager.is_cancelled(task.id) is True

    def test_cancel_task_completed(self):
        """Test that completed tasks cannot be cancelled."""
        manager = TaskManager()
        params = TaskParams(
            start_time=datetime(2026, 1, 6, 10, 0),
            end_time=datetime(2026, 1, 6, 12, 0),
        )

        task = manager.create_task("camera_A1", params)
        manager.update_task_status(task.id, TaskStatus.DONE)

        result = manager.cancel_task(task.id)

        assert result is False

    def test_delete_task(self):
        """Test deleting a task."""
        manager = TaskManager()
        params = TaskParams(
            start_time=datetime(2026, 1, 6, 10, 0),
            end_time=datetime(2026, 1, 6, 12, 0),
        )

        task = manager.create_task("camera_A1", params)
        result = manager.delete_task(task.id)

        assert result is True
        assert manager.get_task(task.id) is None

    def test_delete_task_not_found(self):
        """Test deleting a nonexistent task."""
        manager = TaskManager()
        result = manager.delete_task("nonexistent")
        assert result is False

    def test_complete_task_with_result(self):
        """Test completing a task with result."""
        manager = TaskManager()
        params = TaskParams(
            start_time=datetime(2026, 1, 6, 10, 0),
            end_time=datetime(2026, 1, 6, 12, 0),
        )

        task = manager.create_task("camera_A1", params)
        result = TaskResult(
            matched_files=10,
            output_file="/output/test.mp4",
            output_size_bytes=1024000,
        )

        manager.complete_task(task.id, TaskStatus.DONE, result)

        updated = manager.get_task(task.id)
        assert updated.status == TaskStatus.DONE
        assert updated.result == result
        assert updated.completed_at is not None

    def test_fail_task(self):
        """Test marking a task as failed."""
        manager = TaskManager()
        params = TaskParams(
            start_time=datetime(2026, 1, 6, 10, 0),
            end_time=datetime(2026, 1, 6, 12, 0),
        )

        task = manager.create_task("camera_A1", params)
        manager.fail_task(task.id, "Processing error")

        updated = manager.get_task(task.id)
        assert updated.status == TaskStatus.FAILED
        assert updated.error == "Processing error"


class TestTaskWorker:
    """Tests for the TaskWorker class."""

    @pytest.fixture
    def mock_dependencies(self):
        """Create mock dependencies for TaskWorker."""
        scanner = Mock()
        sampler = Mock()
        detector = Mock()
        manager = Mock()

        return {
            "scanner": scanner,
            "sampler": sampler,
            "detector": detector,
            "manager": manager,
        }

    def test_init(self, mock_dependencies):
        """Test TaskWorker initialization."""
        worker = TaskWorker(
            scanner=mock_dependencies["scanner"],
            sampler=mock_dependencies["sampler"],
            detector=mock_dependencies["detector"],
            task_manager=mock_dependencies["manager"],
            output_path="/output",
            max_workers=4,
        )

        assert worker.max_workers == 4

    @pytest.mark.asyncio
    async def test_process_task_no_files(self, mock_dependencies):
        """Test processing task with no matching files."""
        mock_dependencies["scanner"].get_files_in_time_range.return_value = []

        worker = TaskWorker(
            scanner=mock_dependencies["scanner"],
            sampler=mock_dependencies["sampler"],
            detector=mock_dependencies["detector"],
            task_manager=mock_dependencies["manager"],
            output_path="/output",
        )

        task = Task(
            id="task_1",
            camera="camera_A1",
            params=TaskParams(
                start_time=datetime(2026, 1, 6, 10, 0),
                end_time=datetime(2026, 1, 6, 12, 0),
            ),
        )

        await worker.process_task(task)

        mock_dependencies["manager"].complete_task.assert_called_once()
        call_args = mock_dependencies["manager"].complete_task.call_args
        assert call_args[0][1] == TaskStatus.NOT_FOUND

    @pytest.mark.asyncio
    async def test_process_task_with_person_detected(self, mock_dependencies):
        """Test processing task where person is detected."""
        # Setup mocks
        mock_dependencies["scanner"].get_files_in_time_range.return_value = [
            Path("/data/camera/2026-01-06_10-00-00.ts")
        ]
        mock_dependencies["sampler"].extract_frames.return_value = [b"frame1"]
        mock_dependencies["detector"].has_person.return_value = True

        worker = TaskWorker(
            scanner=mock_dependencies["scanner"],
            sampler=mock_dependencies["sampler"],
            detector=mock_dependencies["detector"],
            task_manager=mock_dependencies["manager"],
            output_path="/output",
        )
        worker._merge_videos = AsyncMock(return_value="/output/task_1.mp4")

        task = Task(
            id="task_1",
            camera="camera_A1",
            params=TaskParams(
                start_time=datetime(2026, 1, 6, 10, 0),
                end_time=datetime(2026, 1, 6, 12, 0),
            ),
        )

        mock_dependencies["manager"].is_cancelled.return_value = False

        await worker.process_task(task)

        mock_dependencies["manager"].complete_task.assert_called_once()

    @pytest.mark.asyncio
    async def test_process_task_cancellation(self, mock_dependencies):
        """Test task cancellation during processing."""
        mock_dependencies["scanner"].get_files_in_time_range.return_value = [
            Path("/data/camera/2026-01-06_10-00-00.ts")
        ]
        mock_dependencies["manager"].is_cancelled.return_value = True

        worker = TaskWorker(
            scanner=mock_dependencies["scanner"],
            sampler=mock_dependencies["sampler"],
            detector=mock_dependencies["detector"],
            task_manager=mock_dependencies["manager"],
            output_path="/output",
        )

        task = Task(
            id="task_1",
            camera="camera_A1",
            params=TaskParams(
                start_time=datetime(2026, 1, 6, 10, 0),
                end_time=datetime(2026, 1, 6, 12, 0),
            ),
        )

        await worker.process_task(task)

        mock_dependencies["manager"].update_task_status.assert_any_call(
            "task_1", TaskStatus.CANCELLED
        )


class TestTaskWorkerMergeVideos:
    """Tests for video merging functionality."""

    @pytest.fixture
    def worker(self):
        """Create a TaskWorker with mocked dependencies."""
        with patch("src.worker.task_worker.Scanner"), \
             patch("src.worker.task_worker.Sampler"), \
             patch("src.worker.task_worker.Detector"), \
             patch("src.worker.task_worker.TaskManager"):
            worker = TaskWorker(
                scanner=Mock(),
                sampler=Mock(),
                detector=Mock(),
                task_manager=Mock(),
                output_path="/output",
            )
            return worker

    @pytest.mark.asyncio
    @patch("src.worker.task_worker.subprocess.run")
    async def test_merge_videos_success(self, mock_run, worker):
        """Test successful video merging."""
        mock_run.return_value = Mock(returncode=0)

        files = [
            Path("/data/camera/2026-01-06_10-00-00.ts"),
            Path("/data/camera/2026-01-06_10-05-00.ts"),
        ]

        with patch("builtins.open", MagicMock()), \
             patch("os.path.getsize", return_value=1024), \
             patch("os.remove"):
            result = await worker._merge_videos(files, "task_1")

        assert result == "/output/task_1.mp4"

    @pytest.mark.asyncio
    @patch("src.worker.task_worker.subprocess.run")
    async def test_merge_videos_failure(self, mock_run, worker):
        """Test handling merge failure."""
        mock_run.side_effect = Exception("FFmpeg error")

        files = [Path("/data/camera/2026-01-06_10-00-00.ts")]

        with patch("builtins.open", MagicMock()):
            result = await worker._merge_videos(files, "task_1")

        assert result is None
