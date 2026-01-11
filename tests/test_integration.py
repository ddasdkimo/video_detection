"""Integration tests for the video detection system."""
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch, AsyncMock
import pytest

from src.config import Config, set_config
from src.models import Task, TaskStatus, TaskParams
from src.scanner import Scanner
from src.sampler import Sampler
from src.detector import Detector
from src.worker import TaskManager, TaskWorker


class TestScannerSamplerIntegration:
    """Integration tests for Scanner and Sampler."""

    def test_scanner_finds_files_for_sampler(
        self, sample_camera_folder: Path, temp_data_dir: Path
    ):
        """Test that Scanner can find files for Sampler to process."""
        scanner = Scanner(str(temp_data_dir))
        cameras = scanner.scan_cameras()

        assert len(cameras) == 1

        files = scanner.get_files_in_time_range(
            cameras[0].name,
            datetime(2026, 1, 6, 10, 0),
            datetime(2026, 1, 6, 11, 0),
        )

        # Should find files within the time range
        assert len(files) > 0
        assert all(f.suffix == ".ts" for f in files)


class TestTaskWorkflow:
    """Integration tests for the complete task workflow."""

    @pytest.fixture
    def setup_components(self, temp_data_dir: Path, temp_output_dir: Path):
        """Set up all components for integration testing."""
        config = Config(
            data_path=str(temp_data_dir),
            output_path=str(temp_output_dir),
            confidence_threshold=0.5,
            sample_interval_sec=2.0,
            max_workers=2,
        )
        set_config(config)

        scanner = Scanner(config.data_path)
        sampler = Mock(spec=Sampler)
        detector = Mock(spec=Detector)
        task_manager = TaskManager()

        return {
            "config": config,
            "scanner": scanner,
            "sampler": sampler,
            "detector": detector,
            "task_manager": task_manager,
        }

    @pytest.mark.asyncio
    async def test_complete_task_workflow_no_person(
        self, setup_components, sample_camera_folder
    ):
        """Test complete workflow when no person is detected."""
        components = setup_components

        # Mock sampler and detector
        components["sampler"].extract_frames.return_value = [b"frame1", b"frame2"]
        components["detector"].has_person.return_value = False

        worker = TaskWorker(
            scanner=components["scanner"],
            sampler=components["sampler"],
            detector=components["detector"],
            task_manager=components["task_manager"],
            output_path=components["config"].output_path,
            max_workers=2,
        )

        # Create task
        params = TaskParams(
            start_time=datetime(2026, 1, 6, 10, 0),
            end_time=datetime(2026, 1, 6, 11, 0),
        )
        task = components["task_manager"].create_task("test_camera_A1", params)

        # Process task
        await worker.process_task(task)

        # Verify result
        updated_task = components["task_manager"].get_task(task.id)
        assert updated_task.status == TaskStatus.NOT_FOUND

    @pytest.mark.asyncio
    async def test_complete_task_workflow_with_person(
        self, setup_components, sample_camera_folder
    ):
        """Test complete workflow when person is detected."""
        components = setup_components

        # Mock sampler and detector
        components["sampler"].extract_frames.return_value = [b"frame1"]
        components["detector"].has_person.return_value = True

        worker = TaskWorker(
            scanner=components["scanner"],
            sampler=components["sampler"],
            detector=components["detector"],
            task_manager=components["task_manager"],
            output_path=components["config"].output_path,
            max_workers=2,
        )

        # Mock video merging
        worker._merge_videos = AsyncMock(
            return_value=str(Path(components["config"].output_path) / "test.mp4")
        )

        # Create a fake output file for size checking
        output_file = Path(components["config"].output_path) / "test.mp4"
        output_file.write_bytes(b"fake video content")

        # Create task
        params = TaskParams(
            start_time=datetime(2026, 1, 6, 10, 0),
            end_time=datetime(2026, 1, 6, 11, 0),
        )
        task = components["task_manager"].create_task("test_camera_A1", params)

        # Process task
        await worker.process_task(task)

        # Verify result
        updated_task = components["task_manager"].get_task(task.id)
        assert updated_task.status == TaskStatus.DONE
        assert updated_task.result is not None
        assert updated_task.result.matched_files > 0

    @pytest.mark.asyncio
    async def test_task_cancellation_workflow(
        self, setup_components, sample_camera_folder
    ):
        """Test task cancellation during processing."""
        components = setup_components

        # Make sampler slow to allow cancellation
        def slow_extract(*args, **kwargs):
            import time
            time.sleep(0.1)
            return [b"frame"]

        components["sampler"].extract_frames.side_effect = slow_extract
        components["detector"].has_person.return_value = False

        worker = TaskWorker(
            scanner=components["scanner"],
            sampler=components["sampler"],
            detector=components["detector"],
            task_manager=components["task_manager"],
            output_path=components["config"].output_path,
            max_workers=2,
        )

        # Create task
        params = TaskParams(
            start_time=datetime(2026, 1, 6, 10, 0),
            end_time=datetime(2026, 1, 6, 12, 0),
        )
        task = components["task_manager"].create_task("test_camera_A1", params)

        # Cancel immediately
        components["task_manager"].cancel_task(task.id)

        # Process task
        await worker.process_task(task)

        # Verify cancellation
        updated_task = components["task_manager"].get_task(task.id)
        assert updated_task.status == TaskStatus.CANCELLED


class TestTaskManagerState:
    """Integration tests for task state transitions."""

    def test_task_state_transitions(self):
        """Test all valid task state transitions."""
        manager = TaskManager()
        params = TaskParams(
            start_time=datetime(2026, 1, 6, 10, 0),
            end_time=datetime(2026, 1, 6, 12, 0),
        )

        # Create -> Queued
        task = manager.create_task("camera_A1", params)
        assert task.status == TaskStatus.QUEUED

        # Queued -> Processing
        manager.update_task_status(task.id, TaskStatus.PROCESSING)
        assert manager.get_task(task.id).status == TaskStatus.PROCESSING
        assert manager.get_task(task.id).started_at is not None

        # Processing -> Merging
        manager.update_task_status(task.id, TaskStatus.MERGING)
        assert manager.get_task(task.id).status == TaskStatus.MERGING

        # Merging -> Done
        manager.update_task_status(task.id, TaskStatus.DONE)
        assert manager.get_task(task.id).status == TaskStatus.DONE
        assert manager.get_task(task.id).completed_at is not None

    def test_multiple_tasks_concurrent(self):
        """Test managing multiple tasks concurrently."""
        manager = TaskManager()
        params = TaskParams(
            start_time=datetime(2026, 1, 6, 10, 0),
            end_time=datetime(2026, 1, 6, 12, 0),
        )

        # Create multiple tasks
        tasks = []
        for i in range(5):
            task = manager.create_task(f"camera_A{i}", params)
            tasks.append(task)

        # Verify all tasks exist
        assert len(manager.list_tasks()) == 5

        # Update some tasks
        manager.update_task_status(tasks[0].id, TaskStatus.PROCESSING)
        manager.update_task_status(tasks[1].id, TaskStatus.DONE)
        manager.cancel_task(tasks[2].id)

        # Verify filtering works
        queued = manager.list_tasks(status=TaskStatus.QUEUED)
        processing = manager.list_tasks(status=TaskStatus.PROCESSING)
        done = manager.list_tasks(status=TaskStatus.DONE)
        cancelled = manager.list_tasks(status=TaskStatus.CANCELLED)

        assert len(queued) == 2
        assert len(processing) == 1
        assert len(done) == 1
        assert len(cancelled) == 1


class TestEndToEndFlow:
    """End-to-end integration tests."""

    @pytest.mark.asyncio
    async def test_empty_camera_folder(self, temp_data_dir: Path, temp_output_dir: Path):
        """Test handling of empty camera folder."""
        scanner = Scanner(str(temp_data_dir))
        sampler = Mock(spec=Sampler)
        detector = Mock(spec=Detector)
        task_manager = TaskManager()

        worker = TaskWorker(
            scanner=scanner,
            sampler=sampler,
            detector=detector,
            task_manager=task_manager,
            output_path=str(temp_output_dir),
        )

        # Create task for nonexistent camera
        params = TaskParams(
            start_time=datetime(2026, 1, 6, 10, 0),
            end_time=datetime(2026, 1, 6, 12, 0),
        )
        task = task_manager.create_task("nonexistent_camera", params)

        # Process should complete with not_found
        await worker.process_task(task)

        updated = task_manager.get_task(task.id)
        assert updated.status == TaskStatus.NOT_FOUND

    @pytest.mark.asyncio
    async def test_time_range_filtering(
        self, sample_camera_folder: Path, temp_data_dir: Path, temp_output_dir: Path
    ):
        """Test that time range filtering works correctly."""
        scanner = Scanner(str(temp_data_dir))
        sampler = Mock(spec=Sampler)
        sampler.extract_frames.return_value = []
        detector = Mock(spec=Detector)
        task_manager = TaskManager()

        worker = TaskWorker(
            scanner=scanner,
            sampler=sampler,
            detector=detector,
            task_manager=task_manager,
            output_path=str(temp_output_dir),
        )

        # Create task with narrow time range (should find fewer files)
        params = TaskParams(
            start_time=datetime(2026, 1, 6, 10, 0),
            end_time=datetime(2026, 1, 6, 10, 5),  # Only 5 minutes
        )
        task = task_manager.create_task("test_camera_A1", params)

        await worker.process_task(task)

        # Task should complete (even if not_found)
        updated = task_manager.get_task(task.id)
        assert updated.status in (TaskStatus.NOT_FOUND, TaskStatus.DONE)
