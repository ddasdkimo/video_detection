"""Tests for the scanner module."""
from datetime import datetime, timezone, timedelta
from pathlib import Path
import pytest

from src.scanner import Scanner, parse_filename_timestamp
from src.models import CameraInfo


class TestParseFilenameTimestamp:
    """Tests for the parse_filename_timestamp function."""

    def test_valid_timestamp(self):
        """Test parsing a valid timestamp from filename."""
        result = parse_filename_timestamp("2026-01-06_10-53-04.ts")
        assert result == datetime(2026, 1, 6, 10, 53, 4)

    def test_valid_timestamp_with_path(self):
        """Test parsing timestamp from full path."""
        result = parse_filename_timestamp("/data/camera/2026-01-06_10-53-04.ts")
        assert result == datetime(2026, 1, 6, 10, 53, 4)

    def test_invalid_format(self):
        """Test that invalid format returns None."""
        result = parse_filename_timestamp("invalid_file.ts")
        assert result is None

    def test_non_ts_extension(self):
        """Test that non-.ts files still parse if format matches."""
        result = parse_filename_timestamp("2026-01-06_10-53-04.mp4")
        # Should still parse the timestamp from the filename
        assert result == datetime(2026, 1, 6, 10, 53, 4)

    def test_partial_timestamp(self):
        """Test that partial timestamp returns None."""
        result = parse_filename_timestamp("2026-01-06.ts")
        assert result is None

    def test_empty_string(self):
        """Test empty string returns None."""
        result = parse_filename_timestamp("")
        assert result is None


class TestScanner:
    """Tests for the Scanner class."""

    def test_scan_cameras_finds_folders_with_ts_files(
        self, multiple_camera_folders: list[Path], temp_data_dir: Path
    ):
        """Test that scan_cameras finds folders containing .ts files."""
        scanner = Scanner(str(temp_data_dir))
        cameras = scanner.scan_cameras()

        assert len(cameras) == 3
        camera_names = {c.name for c in cameras}
        assert camera_names == {"camera_A1", "camera_A2", "camera_B1"}

    def test_scan_cameras_excludes_empty_folders(
        self, multiple_camera_folders: list[Path], temp_data_dir: Path
    ):
        """Test that empty folders are excluded."""
        scanner = Scanner(str(temp_data_dir))
        cameras = scanner.scan_cameras()

        camera_names = {c.name for c in cameras}
        assert "empty_folder" not in camera_names

    def test_scan_cameras_excludes_non_ts_folders(
        self, multiple_camera_folders: list[Path], temp_data_dir: Path
    ):
        """Test that folders without .ts files are excluded."""
        scanner = Scanner(str(temp_data_dir))
        cameras = scanner.scan_cameras()

        camera_names = {c.name for c in cameras}
        assert "other_files" not in camera_names

    def test_scan_cameras_returns_correct_file_count(
        self, sample_camera_folder: Path, temp_data_dir: Path
    ):
        """Test that file_count is correct."""
        scanner = Scanner(str(temp_data_dir))
        cameras = scanner.scan_cameras()

        assert len(cameras) == 1
        assert cameras[0].file_count == 5

    def test_scan_cameras_returns_time_range(
        self, sample_camera_folder: Path, temp_data_dir: Path
    ):
        """Test that earliest and latest times are correct."""
        scanner = Scanner(str(temp_data_dir))
        cameras = scanner.scan_cameras()

        camera = cameras[0]
        assert camera.earliest_time == datetime(2026, 1, 6, 10, 0, 0)
        assert camera.latest_time == datetime(2026, 1, 6, 12, 0, 0)

    def test_scan_cameras_empty_data_dir(self, temp_data_dir: Path):
        """Test scanning an empty data directory."""
        scanner = Scanner(str(temp_data_dir))
        cameras = scanner.scan_cameras()

        assert cameras == []

    def test_scan_cameras_nonexistent_dir(self, temp_dir: Path):
        """Test scanning a nonexistent directory."""
        scanner = Scanner(str(temp_dir / "nonexistent"))
        cameras = scanner.scan_cameras()

        assert cameras == []

    def test_get_camera_by_name(
        self, sample_camera_folder: Path, temp_data_dir: Path
    ):
        """Test getting a specific camera by name."""
        scanner = Scanner(str(temp_data_dir))
        camera = scanner.get_camera_by_name("test_camera_A1")

        assert camera is not None
        assert camera.name == "test_camera_A1"

    def test_get_camera_by_name_not_found(self, temp_data_dir: Path):
        """Test getting a nonexistent camera returns None."""
        scanner = Scanner(str(temp_data_dir))
        camera = scanner.get_camera_by_name("nonexistent")

        assert camera is None


class TestScannerFilterByTimeRange:
    """Tests for filtering files by time range."""

    def test_filter_within_range(
        self, sample_camera_folder: Path, temp_data_dir: Path
    ):
        """Test filtering files within a time range."""
        scanner = Scanner(str(temp_data_dir))

        start = datetime(2026, 1, 6, 10, 0, 0)
        end = datetime(2026, 1, 6, 10, 30, 0)

        files = scanner.get_files_in_time_range(
            "test_camera_A1", start, end
        )

        # Should include 10:00:00, 10:05:00, 10:10:00
        assert len(files) == 3

    def test_filter_exact_boundaries(
        self, sample_camera_folder: Path, temp_data_dir: Path
    ):
        """Test that exact boundary times are included."""
        scanner = Scanner(str(temp_data_dir))

        start = datetime(2026, 1, 6, 10, 0, 0)
        end = datetime(2026, 1, 6, 10, 0, 0)

        files = scanner.get_files_in_time_range(
            "test_camera_A1", start, end
        )

        # Should include exactly the 10:00:00 file
        assert len(files) == 1
        assert "10-00-00" in str(files[0])

    def test_filter_no_matches(
        self, sample_camera_folder: Path, temp_data_dir: Path
    ):
        """Test filtering with no matching files."""
        scanner = Scanner(str(temp_data_dir))

        start = datetime(2026, 1, 6, 20, 0, 0)
        end = datetime(2026, 1, 6, 21, 0, 0)

        files = scanner.get_files_in_time_range(
            "test_camera_A1", start, end
        )

        assert files == []

    def test_filter_returns_sorted_files(
        self, sample_camera_folder: Path, temp_data_dir: Path
    ):
        """Test that filtered files are sorted by timestamp."""
        scanner = Scanner(str(temp_data_dir))

        start = datetime(2026, 1, 6, 10, 0, 0)
        end = datetime(2026, 1, 6, 12, 0, 0)

        files = scanner.get_files_in_time_range(
            "test_camera_A1", start, end
        )

        # Verify files are sorted
        timestamps = [parse_filename_timestamp(str(f)) for f in files]
        assert timestamps == sorted(timestamps)

    def test_filter_nonexistent_camera(self, temp_data_dir: Path):
        """Test filtering on nonexistent camera returns empty list."""
        scanner = Scanner(str(temp_data_dir))

        start = datetime(2026, 1, 6, 10, 0, 0)
        end = datetime(2026, 1, 6, 12, 0, 0)

        files = scanner.get_files_in_time_range(
            "nonexistent", start, end
        )

        assert files == []

    def test_filter_invalid_time_range(
        self, sample_camera_folder: Path, temp_data_dir: Path
    ):
        """Test filtering with end before start returns empty list."""
        scanner = Scanner(str(temp_data_dir))

        start = datetime(2026, 1, 6, 12, 0, 0)
        end = datetime(2026, 1, 6, 10, 0, 0)

        files = scanner.get_files_in_time_range(
            "test_camera_A1", start, end
        )

        assert files == []
