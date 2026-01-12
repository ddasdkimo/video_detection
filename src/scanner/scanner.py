"""Scanner module for discovering camera folders and filtering video files."""
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Optional, List

from src.models import CameraInfo


# Regex pattern for parsing timestamp from filename
# Matches: YYYY-MM-DD_HH-MM-SS
TIMESTAMP_PATTERN = re.compile(r"(\d{4})-(\d{2})-(\d{2})_(\d{2})-(\d{2})-(\d{2})")


def parse_filename_timestamp(filename: str) -> Optional[datetime]:
    """Parse timestamp from a filename.

    Args:
        filename: The filename or full path to parse.
            Expected format: YYYY-MM-DD_HH-MM-SS.ts

    Returns:
        The parsed datetime, or None if parsing fails.
    """
    if not filename:
        return None

    # Get just the filename if a path was provided
    basename = os.path.basename(filename)

    match = TIMESTAMP_PATTERN.search(basename)
    if not match:
        return None

    try:
        year, month, day, hour, minute, second = map(int, match.groups())
        return datetime(year, month, day, hour, minute, second)
    except ValueError:
        return None


class Scanner:
    """Scanner for discovering camera folders and their video files."""

    def __init__(self, data_path: str):
        """Initialize the scanner.

        Args:
            data_path: Path to the data directory containing camera folders.
        """
        self.data_path = Path(data_path)

    def scan_cameras(self) -> List[CameraInfo]:
        """Scan for camera folders containing .ts files.

        Returns:
            List of CameraInfo objects for folders containing .ts files.
        """
        if not self.data_path.exists():
            return []

        cameras = []

        # Scan only one level deep
        for item in self.data_path.iterdir():
            if not item.is_dir():
                continue

            # Find all .ts files in this folder
            ts_files = list(item.glob("*.ts"))
            if not ts_files:
                continue

            # Parse timestamps from all files
            timestamps = []
            for ts_file in ts_files:
                ts = parse_filename_timestamp(ts_file.name)
                if ts:
                    timestamps.append(ts)

            # Determine time range
            earliest = min(timestamps) if timestamps else None
            latest = max(timestamps) if timestamps else None

            camera = CameraInfo(
                name=item.name,
                path=str(item),
                file_count=len(ts_files),
                earliest_time=earliest,
                latest_time=latest,
            )
            cameras.append(camera)

        # Sort by name
        cameras.sort(key=lambda c: c.name)
        return cameras

    def get_camera_by_name(self, name: str) -> Optional[CameraInfo]:
        """Get a specific camera by name.

        Args:
            name: The camera folder name.

        Returns:
            CameraInfo if found, None otherwise.
        """
        camera_path = self.data_path / name
        if not camera_path.exists() or not camera_path.is_dir():
            return None

        ts_files = list(camera_path.glob("*.ts"))
        if not ts_files:
            return None

        timestamps = []
        for ts_file in ts_files:
            ts = parse_filename_timestamp(ts_file.name)
            if ts:
                timestamps.append(ts)

        return CameraInfo(
            name=name,
            path=str(camera_path),
            file_count=len(ts_files),
            earliest_time=min(timestamps) if timestamps else None,
            latest_time=max(timestamps) if timestamps else None,
        )

    def get_files_in_time_range(
        self, camera_name: str, start_time: datetime, end_time: datetime
    ) -> List[Path]:
        """Get files within a time range for a specific camera.

        Args:
            camera_name: The camera folder name.
            start_time: Start of the time range (inclusive).
            end_time: End of the time range (inclusive).

        Returns:
            List of file paths sorted by timestamp.
        """
        # Convert to naive datetime if timezone-aware (filenames have no timezone)
        if start_time.tzinfo is not None:
            start_time = start_time.replace(tzinfo=None)
        if end_time.tzinfo is not None:
            end_time = end_time.replace(tzinfo=None)

        # Validate time range
        if start_time > end_time:
            return []

        camera_path = self.data_path / camera_name
        if not camera_path.exists():
            return []

        matching_files = []

        for ts_file in camera_path.glob("*.ts"):
            timestamp = parse_filename_timestamp(ts_file.name)
            if timestamp is None:
                continue

            if start_time <= timestamp <= end_time:
                matching_files.append((timestamp, ts_file))

        # Sort by timestamp
        matching_files.sort(key=lambda x: x[0])

        return [f for _, f in matching_files]
