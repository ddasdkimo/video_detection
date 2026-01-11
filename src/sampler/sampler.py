"""Sampler module for extracting frames from video files."""
import subprocess
from typing import Optional, Generator, Any
from threading import Event


class Sampler:
    """Extracts frames from video files using FFmpeg."""

    def __init__(self, interval_sec: float = 2.0):
        """Initialize the sampler.

        Args:
            interval_sec: Interval between frame extractions in seconds.
        """
        self.interval_sec = interval_sec

    def get_video_duration(self, video_path: str) -> Optional[float]:
        """Get the duration of a video file using ffprobe.

        Args:
            video_path: Path to the video file.

        Returns:
            Duration in seconds, or None if it cannot be determined.
        """
        try:
            result = subprocess.run(
                [
                    "ffprobe",
                    "-v", "error",
                    "-show_entries", "format=duration",
                    "-of", "default=noprint_wrappers=1:nokey=1",
                    video_path,
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            return float(result.stdout.strip())
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, ValueError):
            return None

    def extract_frame_at_timestamp(
        self, video_path: str, timestamp_sec: float
    ) -> Optional[bytes]:
        """Extract a single frame at a specific timestamp.

        Uses fast seeking by placing -ss before -i.

        Args:
            video_path: Path to the video file.
            timestamp_sec: Timestamp in seconds to extract the frame.

        Returns:
            Frame data as JPEG bytes, or None on failure.
        """
        try:
            result = subprocess.run(
                [
                    "ffmpeg",
                    "-ss", str(timestamp_sec),
                    "-i", video_path,
                    "-vframes", "1",
                    "-f", "image2",
                    "-c:v", "mjpeg",
                    "-q:v", "2",
                    "pipe:1",
                ],
                capture_output=True,
                timeout=30,
            )
            if result.returncode == 0 and result.stdout:
                return result.stdout
            return None
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            return None

    def extract_frames(
        self,
        video_path: str,
        cancel_event: Optional[Event] = None,
    ) -> Generator[bytes, None, None]:
        """Extract frames from a video at regular intervals.

        Args:
            video_path: Path to the video file.
            cancel_event: Optional threading Event to cancel extraction.

        Yields:
            Frame data as JPEG bytes.
        """
        duration = self.get_video_duration(video_path)
        if duration is None:
            return

        timestamp = 0.0
        while timestamp < duration:
            # Check for cancellation
            if cancel_event and cancel_event.is_set():
                return

            frame = self.extract_frame_at_timestamp(video_path, timestamp)
            if frame:
                yield frame

            timestamp += self.interval_sec
