"""WebSocket manager for real-time progress updates."""
import asyncio
import json
from typing import Set, Dict, Any
from fastapi import WebSocket


class WebSocketManager:
    """Manages WebSocket connections for broadcasting task updates."""

    def __init__(self):
        """Initialize the WebSocket manager."""
        self._connections: Set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket) -> None:
        """Accept and track a new WebSocket connection.

        Args:
            websocket: The WebSocket to connect.
        """
        await websocket.accept()
        async with self._lock:
            self._connections.add(websocket)

    async def disconnect(self, websocket: WebSocket) -> None:
        """Remove a WebSocket connection.

        Args:
            websocket: The WebSocket to disconnect.
        """
        async with self._lock:
            self._connections.discard(websocket)

    async def broadcast(self, message: Dict[str, Any]) -> None:
        """Broadcast a message to all connected clients.

        Args:
            message: The message to broadcast.
        """
        if not self._connections:
            return

        message_json = json.dumps(message, default=str)

        async with self._lock:
            disconnected = set()

            for websocket in self._connections:
                try:
                    await websocket.send_text(message_json)
                except Exception:
                    disconnected.add(websocket)

            # Remove disconnected clients
            self._connections -= disconnected

    async def send_task_update(
        self, task_id: str, task_data: Dict[str, Any]
    ) -> None:
        """Send a task update to all clients.

        Args:
            task_id: The task ID.
            task_data: The task data to send.
        """
        message = {
            "type": "task_update",
            "task_id": task_id,
            **task_data,
        }
        await self.broadcast(message)

    async def send_task_complete(
        self, task_id: str, status: str, result: Dict[str, Any] = None
    ) -> None:
        """Send a task completion message.

        Args:
            task_id: The task ID.
            status: The final status.
            result: Optional result data.
        """
        message = {
            "type": "task_complete",
            "task_id": task_id,
            "status": status,
        }
        if result:
            message["result"] = result

        await self.broadcast(message)

    async def send_task_error(
        self, task_id: str, error: str
    ) -> None:
        """Send a task error message.

        Args:
            task_id: The task ID.
            error: The error message.
        """
        message = {
            "type": "task_error",
            "task_id": task_id,
            "status": "failed",
            "error": error,
        }
        await self.broadcast(message)

    @property
    def connection_count(self) -> int:
        """Get the number of active connections."""
        return len(self._connections)
