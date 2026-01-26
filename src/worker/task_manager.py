"""Task manager for handling task state and queue."""
import uuid
from datetime import datetime
from threading import Lock, Event
from typing import Dict, List, Optional

from src.models import Task, TaskStatus, TaskParams, TaskProgress, TaskResult


class TaskManager:
    """Manages task state and provides CRUD operations."""

    def __init__(self):
        """Initialize the task manager."""
        self._tasks: Dict[str, Task] = {}
        self._cancel_events: Dict[str, Event] = {}
        self._lock = Lock()

    def create_task(self, camera: str, params: TaskParams) -> Task:
        """Create a new task.

        Args:
            camera: The camera folder name.
            params: Task parameters.

        Returns:
            The created Task object.
        """
        task_id = f"task_{uuid.uuid4().hex[:12]}"

        task = Task(
            id=task_id,
            camera=camera,
            status=TaskStatus.QUEUED,
            params=params,
            progress=TaskProgress(),
            created_at=datetime.now(),
        )

        with self._lock:
            self._tasks[task_id] = task
            self._cancel_events[task_id] = Event()

        return task

    def get_task(self, task_id: str) -> Optional[Task]:
        """Get a task by ID.

        Args:
            task_id: The task ID.

        Returns:
            The Task if found, None otherwise.
        """
        with self._lock:
            return self._tasks.get(task_id)

    def list_tasks(self, status: Optional[TaskStatus] = None) -> List[Task]:
        """List all tasks, optionally filtered by status.

        Args:
            status: Optional status to filter by.

        Returns:
            List of tasks.
        """
        with self._lock:
            tasks = list(self._tasks.values())

        if status is not None:
            tasks = [t for t in tasks if t.status == status]

        # Sort by created_at descending
        tasks.sort(key=lambda t: t.created_at, reverse=True)
        return tasks

    def update_task_status(self, task_id: str, status: TaskStatus) -> bool:
        """Update task status.

        Args:
            task_id: The task ID.
            status: The new status.

        Returns:
            True if updated, False if task not found.
        """
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return False

            task.status = status

            if status == TaskStatus.PROCESSING and task.started_at is None:
                task.started_at = datetime.now()
            elif status in (
                TaskStatus.DONE,
                TaskStatus.NOT_FOUND,
                TaskStatus.FAILED,
                TaskStatus.CANCELLED,
            ):
                task.completed_at = datetime.now()

            return True

    def update_task_progress(
        self, task_id: str, processed: int, total: int
    ) -> bool:
        """Update task progress.

        Args:
            task_id: The task ID.
            processed: Number of processed files.
            total: Total number of files.

        Returns:
            True if updated, False if task not found.
        """
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return False

            percentage = (processed / total * 100) if total > 0 else 0.0
            task.progress = TaskProgress(
                processed_files=processed,
                total_files=total,
                percentage=round(percentage, 1),
            )
            return True

    def cancel_task(self, task_id: str) -> bool:
        """Cancel a task.

        Args:
            task_id: The task ID.

        Returns:
            True if cancelled, False if task not found or cannot be cancelled.
        """
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return False

            # Can only cancel queued or processing tasks
            if task.status not in (TaskStatus.QUEUED, TaskStatus.PROCESSING):
                return False

            # Set cancel event for processing tasks
            if task_id in self._cancel_events:
                self._cancel_events[task_id].set()

            task.status = TaskStatus.CANCELLED
            task.completed_at = datetime.now()
            return True

    def is_cancelled(self, task_id: str) -> bool:
        """Check if a task is cancelled.

        Args:
            task_id: The task ID.

        Returns:
            True if the task is cancelled.
        """
        with self._lock:
            event = self._cancel_events.get(task_id)
            if event:
                return event.is_set()
            return False

    def get_cancel_event(self, task_id: str) -> Optional[Event]:
        """Get the cancel event for a task.

        Args:
            task_id: The task ID.

        Returns:
            The cancel Event, or None if not found.
        """
        with self._lock:
            return self._cancel_events.get(task_id)

    def delete_task(self, task_id: str) -> bool:
        """Delete a task.

        Args:
            task_id: The task ID.

        Returns:
            True if deleted, False if not found.
        """
        with self._lock:
            if task_id not in self._tasks:
                return False

            del self._tasks[task_id]
            if task_id in self._cancel_events:
                del self._cancel_events[task_id]

            return True

    def delete_all_tasks(self) -> int:
        """Delete all tasks.

        Returns:
            Number of tasks deleted.
        """
        with self._lock:
            count = len(self._tasks)
            self._tasks.clear()
            self._cancel_events.clear()
            return count

    def get_completed_tasks_with_output(self) -> List[Task]:
        """Get all completed tasks that have output files.

        Returns:
            List of tasks with status DONE and valid output files.
        """
        with self._lock:
            return [
                task for task in self._tasks.values()
                if task.status == TaskStatus.DONE
                and task.result
                and task.result.output_file
            ]

    def complete_task(
        self,
        task_id: str,
        status: TaskStatus,
        result: Optional[TaskResult] = None,
    ) -> bool:
        """Complete a task with result.

        Args:
            task_id: The task ID.
            status: The final status.
            result: Optional task result.

        Returns:
            True if updated, False if not found.
        """
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return False

            task.status = status
            task.result = result
            task.completed_at = datetime.now()
            return True

    def fail_task(self, task_id: str, error: str) -> bool:
        """Mark a task as failed.

        Args:
            task_id: The task ID.
            error: The error message.

        Returns:
            True if updated, False if not found.
        """
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return False

            task.status = TaskStatus.FAILED
            task.error = error
            task.completed_at = datetime.now()
            return True
