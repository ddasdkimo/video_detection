"""Main FastAPI application entry point."""
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse

from src.config import get_config
from src.scanner import Scanner
from src.sampler import Sampler
from src.detector import Detector
from src.worker import TaskManager, TaskWorker
from src.api.routes import create_router
from src.api.log_mapper import create_log_mapper_router
from src.api.cvat import create_cvat_router
from src.api.proxy import create_proxy_router
from src.api.websocket import WebSocketManager


# Global instances
scanner: Scanner = None
sampler: Sampler = None
detector: Detector = None
task_manager: TaskManager = None
task_worker: TaskWorker = None
ws_manager: WebSocketManager = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    global scanner, sampler, detector, task_manager, task_worker, ws_manager

    config = get_config()

    # Initialize components
    scanner = Scanner(config.data_path)
    sampler = Sampler(keyframe_interval=config.keyframe_interval)
    detector = Detector(
        confidence_threshold=config.confidence_threshold,
        model_name=config.model_name,
    )
    task_manager = TaskManager()
    ws_manager = WebSocketManager()

    task_worker = TaskWorker(
        scanner=scanner,
        sampler=sampler,
        detector=detector,
        task_manager=task_manager,
        output_path=config.output_path,
        max_workers=config.max_workers,
    )

    # Store components in app state for routes to access
    app.state.scanner = scanner
    app.state.task_manager = task_manager
    app.state.task_worker = task_worker
    app.state.ws_manager = ws_manager

    yield

    # Cleanup
    task_worker.shutdown()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title="Video Person Detection Tool",
        description="Docker-based tool for detecting persons in video files",
        version="1.0.0",
        lifespan=lifespan,
    )

    # Root redirect to static index
    @app.get("/")
    async def root():
        return RedirectResponse(url="/static/index.html")

    # Include API router - routes are created with app.state access
    router = create_router()
    app.include_router(router, prefix="/api")

    # Include log mapper router
    log_mapper_router = create_log_mapper_router()
    app.include_router(log_mapper_router, prefix="/api")

    # Include CVAT router
    cvat_router = create_cvat_router()
    app.include_router(cvat_router, prefix="/api")

    # Include Proxy router
    proxy_router = create_proxy_router()
    app.include_router(proxy_router, prefix="/api")

    # Mount static files AFTER API routes
    static_path = os.path.join(os.path.dirname(__file__), "..", "static")
    if os.path.exists(static_path):
        app.mount("/static", StaticFiles(directory=static_path, html=True), name="static")

    return app


# Create app instance
app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
