"""Task worker for processing video detection tasks."""
import asyncio
import os
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List, Optional, Callable, Any

from src.models import Task, TaskStatus, TaskResult
from src.scanner import Scanner
from src.sampler import Sampler
from src.detector import Detector
from .task_manager import TaskManager


class TaskWorker:
    """Worker for processing video detection tasks."""

    def __init__(
        self,
        scanner: Scanner,
        sampler: Sampler,
        detector: Detector,
        task_manager: TaskManager,
        output_path: str,
        max_workers: int = 10,
        progress_callback: Optional[Callable[[str, dict], Any]] = None,
    ):
        """Initialize the task worker.

        Args:
            scanner: Scanner instance for finding files.
            sampler: Sampler instance for extracting frames.
            detector: Detector instance for person detection.
            task_manager: TaskManager for updating task state.
            output_path: Path for output files.
            max_workers: Maximum concurrent workers.
            progress_callback: Optional callback for progress updates.
        """
        self.scanner = scanner
        self.sampler = sampler
        self.detector = detector
        self.task_manager = task_manager
        self.output_path = output_path
        self.max_workers = max_workers
        self.progress_callback = progress_callback
        self._executor = ThreadPoolExecutor(max_workers=max_workers)

    async def process_task(self, task: Task) -> None:
        """Process a single task.

        Args:
            task: The task to process.
        """
        task_id = task.id

        # Update status to processing
        self.task_manager.update_task_status(task_id, TaskStatus.PROCESSING)
        await self._notify_progress(task_id)

        try:
            # Get files in time range
            files = self.scanner.get_files_in_time_range(
                task.camera,
                task.params.start_time,
                task.params.end_time,
            )

            if not files:
                self.task_manager.complete_task(
                    task_id,
                    TaskStatus.NOT_FOUND,
                    TaskResult(matched_files=0),
                )
                await self._notify_progress(task_id)
                return

            total_files = len(files)
            self.task_manager.update_task_progress(task_id, 0, total_files)
            await self._notify_progress(task_id)

            # Process files in parallel batches
            matched_files = []
            cancel_event = self.task_manager.get_cancel_event(task_id)
            processed_count = 0
            max_matches = task.params.max_matches  # 0 = unlimited

            # Process in batches of max_workers
            batch_size = self.max_workers
            for batch_start in range(0, total_files, batch_size):
                # Check for cancellation
                if self.task_manager.is_cancelled(task_id):
                    self.task_manager.update_task_status(
                        task_id, TaskStatus.CANCELLED
                    )
                    await self._notify_progress(task_id)
                    return

                # Check if max_matches reached
                if max_matches > 0 and len(matched_files) >= max_matches:
                    break

                batch_end = min(batch_start + batch_size, total_files)
                batch_files = files[batch_start:batch_end]

                # Process batch in parallel
                tasks = [
                    self._process_file(file_path, cancel_event)
                    for file_path in batch_files
                ]
                results = await asyncio.gather(*tasks)

                # Collect matched files
                for file_path, has_person in zip(batch_files, results):
                    if has_person:
                        matched_files.append(file_path)
                        # Check if max_matches reached after adding
                        if max_matches > 0 and len(matched_files) >= max_matches:
                            break

                # Update progress
                processed_count += len(batch_files)
                self.task_manager.update_task_progress(
                    task_id, processed_count, total_files
                )
                await self._notify_progress(task_id)

            # Check for cancellation again
            if self.task_manager.is_cancelled(task_id):
                self.task_manager.update_task_status(
                    task_id, TaskStatus.CANCELLED
                )
                await self._notify_progress(task_id)
                return

            # Handle results
            if not matched_files:
                self.task_manager.complete_task(
                    task_id,
                    TaskStatus.NOT_FOUND,
                    TaskResult(matched_files=0),
                )
                await self._notify_progress(task_id)
                return

            # Merge matched videos
            self.task_manager.update_task_status(task_id, TaskStatus.MERGING)
            await self._notify_progress(task_id)

            output_file = await self._merge_videos(matched_files, task_id)

            if output_file:
                output_size = os.path.getsize(output_file)
                self.task_manager.complete_task(
                    task_id,
                    TaskStatus.DONE,
                    TaskResult(
                        matched_files=len(matched_files),
                        output_file=output_file,
                        output_size_bytes=output_size,
                    ),
                )
            else:
                self.task_manager.fail_task(task_id, "Failed to merge videos")

            await self._notify_progress(task_id)

        except Exception as e:
            self.task_manager.fail_task(task_id, str(e))
            await self._notify_progress(task_id)

    async def _process_file(
        self, file_path: Path, cancel_event
    ) -> bool:
        """Process a single video file to detect person.

        Args:
            file_path: Path to the video file.
            cancel_event: Event to check for cancellation.

        Returns:
            True if person was detected in any frame.
        """
        loop = asyncio.get_event_loop()

        def process():
            for frame in self.sampler.extract_frames(
                str(file_path), cancel_event
            ):
                if cancel_event and cancel_event.is_set():
                    return False

                if self.detector.has_person(frame):
                    return True

            return False

        return await loop.run_in_executor(self._executor, process)

    async def _merge_videos(
        self, files: List[Path], task_id: str
    ) -> Optional[str]:
        """Merge video files using FFmpeg.

        Args:
            files: List of video file paths.
            task_id: Task ID for output filename.

        Returns:
            Path to the output file, or None on failure.
        """
        output_file = os.path.join(self.output_path, f"{task_id}.mp4")

        # Create concat file
        concat_file = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".txt", delete=False
            ) as f:
                for file_path in files:
                    f.write(f"file '{file_path}'\n")
                concat_file = f.name

            # Run FFmpeg concat
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(
                None,
                lambda: subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-f", "concat",
                        "-safe", "0",
                        "-i", concat_file,
                        "-c", "copy",
                        output_file,
                    ],
                    check=True,
                    capture_output=True,
                ),
            )

            return output_file

        except Exception:
            return None

        finally:
            if concat_file and os.path.exists(concat_file):
                os.remove(concat_file)

    async def _notify_progress(self, task_id: str) -> None:
        """Notify progress callback if set.

        Args:
            task_id: The task ID.
        """
        if self.progress_callback:
            task = self.task_manager.get_task(task_id)
            if task:
                await self.progress_callback(task_id, task.model_dump())

    def shutdown(self) -> None:
        """Shutdown the executor."""
        self._executor.shutdown(wait=True)
