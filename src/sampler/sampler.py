"""Sampler module for extracting keyframes from video files."""
import subprocess
import tempfile
import os
from typing import Optional, Generator, List
from threading import Event


class Sampler:
    """Extracts keyframes from video files using FFmpeg."""

    def __init__(self, keyframe_interval: int = 10):
        """Initialize the sampler.

        Args:
            keyframe_interval: Extract every N keyframes (1 = all keyframes).
        """
        self.keyframe_interval = keyframe_interval

    def extract_keyframes_batch(
        self,
        video_path: str,
        cancel_event: Optional[Event] = None,
    ) -> List[bytes]:
        """Extract keyframes using skip_frame nokey for speed.

        This only decodes I-frames (keyframes), skipping P/B frames.

        Args:
            video_path: Path to the video file.
            cancel_event: Optional threading Event to cancel extraction.

        Returns:
            List of frame data as JPEG bytes.
        """
        if cancel_event and cancel_event.is_set():
            return []

        # Create temp directory for frames
        temp_dir = tempfile.mkdtemp(prefix="keyframes_")
        frames = []

        try:
            # Build ffmpeg command for keyframe extraction
            # -skip_frame nokey: only decode keyframes (I-frames)
            # -vsync vfr: variable frame rate output
            # select filter: pick every N keyframes
            if self.keyframe_interval > 1:
                vf_filter = f"select=not(mod(n\\,{self.keyframe_interval}))"
                cmd = [
                    "ffmpeg",
                    "-skip_frame", "nokey",
                    "-i", video_path,
                    "-vsync", "vfr",
                    "-vf", vf_filter,
                    "-f", "image2",
                    "-q:v", "2",
                    os.path.join(temp_dir, "frame_%04d.jpg"),
                ]
            else:
                # Extract all keyframes
                cmd = [
                    "ffmpeg",
                    "-skip_frame", "nokey",
                    "-i", video_path,
                    "-vsync", "vfr",
                    "-f", "image2",
                    "-q:v", "2",
                    os.path.join(temp_dir, "frame_%04d.jpg"),
                ]

            result = subprocess.run(
                cmd,
                capture_output=True,
                timeout=120,
            )

            if result.returncode != 0:
                return []

            # Check for cancellation
            if cancel_event and cancel_event.is_set():
                return []

            # Read all frames from temp directory
            frame_files = sorted(
                [f for f in os.listdir(temp_dir) if f.endswith(".jpg")]
            )

            for frame_file in frame_files:
                if cancel_event and cancel_event.is_set():
                    break

                frame_path = os.path.join(temp_dir, frame_file)
                with open(frame_path, "rb") as f:
                    frames.append(f.read())

            return frames

        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            return []

        finally:
            # Cleanup temp directory
            for f in os.listdir(temp_dir):
                try:
                    os.remove(os.path.join(temp_dir, f))
                except OSError:
                    pass
            try:
                os.rmdir(temp_dir)
            except OSError:
                pass

    def extract_frames(
        self,
        video_path: str,
        cancel_event: Optional[Event] = None,
    ) -> Generator[bytes, None, None]:
        """Extract keyframes from a video.

        Args:
            video_path: Path to the video file.
            cancel_event: Optional threading Event to cancel extraction.

        Yields:
            Frame data as JPEG bytes.
        """
        frames = self.extract_keyframes_batch(video_path, cancel_event)
        for frame in frames:
            if cancel_event and cancel_event.is_set():
                return
            yield frame
