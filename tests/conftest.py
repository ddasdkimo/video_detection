"""Pytest configuration and shared fixtures."""
import os
import tempfile
import shutil
from datetime import datetime
from pathlib import Path
from typing import Generator
import pytest
from fastapi.testclient import TestClient

from src.config import Config, set_config
from src.models import TaskParams, TaskStatus


@pytest.fixture
def temp_dir() -> Generator[Path, None, None]:
    """Create a temporary directory for tests."""
    temp_path = Path(tempfile.mkdtemp())
    yield temp_path
    shutil.rmtree(temp_path, ignore_errors=True)


@pytest.fixture
def temp_data_dir(temp_dir: Path) -> Path:
    """Create a temporary data directory structure."""
    data_dir = temp_dir / "data"
    data_dir.mkdir()
    return data_dir


@pytest.fixture
def temp_output_dir(temp_dir: Path) -> Path:
    """Create a temporary output directory."""
    output_dir = temp_dir / "output"
    output_dir.mkdir()
    return output_dir


@pytest.fixture
def sample_camera_folder(temp_data_dir: Path) -> Path:
    """Create a sample camera folder with .ts files."""
    camera_dir = temp_data_dir / "test_camera_A1"
    camera_dir.mkdir()

    # Create sample .ts files with timestamps
    timestamps = [
        "2026-01-06_10-00-00",
        "2026-01-06_10-05-00",
        "2026-01-06_10-10-00",
        "2026-01-06_11-00-00",
        "2026-01-06_12-00-00",
    ]

    for ts in timestamps:
        (camera_dir / f"{ts}.ts").touch()

    return camera_dir


@pytest.fixture
def multiple_camera_folders(temp_data_dir: Path) -> list[Path]:
    """Create multiple camera folders for testing."""
    cameras = []

    for name in ["camera_A1", "camera_A2", "camera_B1"]:
        camera_dir = temp_data_dir / name
        camera_dir.mkdir()

        # Create sample files
        for i in range(3):
            hour = 10 + i
            (camera_dir / f"2026-01-06_{hour:02d}-00-00.ts").touch()

        cameras.append(camera_dir)

    # Create an empty folder (should be excluded)
    empty_dir = temp_data_dir / "empty_folder"
    empty_dir.mkdir()

    # Create a folder with non-.ts files (should be excluded)
    other_dir = temp_data_dir / "other_files"
    other_dir.mkdir()
    (other_dir / "file.txt").touch()

    return cameras


@pytest.fixture
def test_config(temp_data_dir: Path, temp_output_dir: Path) -> Config:
    """Create a test configuration."""
    config = Config(
        data_path=str(temp_data_dir),
        output_path=str(temp_output_dir),
        confidence_threshold=0.5,
        sample_interval_sec=2.0,
        max_workers=2,
    )
    set_config(config)
    return config


@pytest.fixture
def sample_task_params() -> TaskParams:
    """Create sample task parameters."""
    return TaskParams(
        start_time=datetime(2026, 1, 6, 10, 0, 0),
        end_time=datetime(2026, 1, 6, 12, 0, 0),
        confidence_threshold=0.5,
        sample_interval_sec=2.0,
    )


@pytest.fixture
def sample_ts_content() -> bytes:
    """Create minimal valid-ish binary content for testing.

    Note: This is not a valid .ts file, just placeholder bytes for testing
    file operations. For actual video processing tests, use mock/stub.
    """
    return b"\x00" * 1024


@pytest.fixture
def camera_with_content(sample_camera_folder: Path, sample_ts_content: bytes) -> Path:
    """Create a camera folder with actual file content."""
    for ts_file in sample_camera_folder.glob("*.ts"):
        ts_file.write_bytes(sample_ts_content)
    return sample_camera_folder
