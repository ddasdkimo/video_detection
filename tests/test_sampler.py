"""Tests for the sampler module."""
import subprocess
from pathlib import Path
from unittest.mock import Mock, patch, MagicMock
import pytest

from src.sampler import Sampler


class TestSampler:
    """Tests for the Sampler class."""

    def test_init_default_interval(self):
        """Test default sample interval."""
        sampler = Sampler()
        assert sampler.interval_sec == 2.0

    def test_init_custom_interval(self):
        """Test custom sample interval."""
        sampler = Sampler(interval_sec=5.0)
        assert sampler.interval_sec == 5.0

    @patch("src.sampler.sampler.subprocess.run")
    def test_get_video_duration(self, mock_run):
        """Test getting video duration using ffprobe."""
        mock_run.return_value = Mock(
            stdout="123.456",
            returncode=0
        )

        sampler = Sampler()
        duration = sampler.get_video_duration("/path/to/video.ts")

        assert duration == 123.456
        mock_run.assert_called_once()

    @patch("src.sampler.sampler.subprocess.run")
    def test_get_video_duration_failure(self, mock_run):
        """Test handling ffprobe failure."""
        mock_run.side_effect = subprocess.CalledProcessError(1, "ffprobe")

        sampler = Sampler()
        duration = sampler.get_video_duration("/path/to/video.ts")

        assert duration is None

    @patch("src.sampler.sampler.subprocess.run")
    def test_extract_frame_at_timestamp(self, mock_run):
        """Test extracting a single frame at a specific timestamp."""
        expected_data = b"fake_image_data"
        mock_run.return_value = Mock(
            stdout=expected_data,
            returncode=0
        )

        sampler = Sampler()
        frame = sampler.extract_frame_at_timestamp("/path/to/video.ts", 10.0)

        assert frame == expected_data
        mock_run.assert_called_once()

        # Verify ffmpeg command includes -ss for seeking
        call_args = mock_run.call_args
        cmd = call_args[0][0]
        assert "-ss" in cmd
        assert "10.0" in cmd or "10" in cmd

    @patch("src.sampler.sampler.subprocess.run")
    def test_extract_frame_failure(self, mock_run):
        """Test handling frame extraction failure."""
        mock_run.side_effect = subprocess.CalledProcessError(1, "ffmpeg")

        sampler = Sampler()
        frame = sampler.extract_frame_at_timestamp("/path/to/video.ts", 10.0)

        assert frame is None

    @patch.object(Sampler, "get_video_duration")
    @patch.object(Sampler, "extract_frame_at_timestamp")
    def test_extract_frames_generator(self, mock_extract, mock_duration):
        """Test extracting frames as a generator."""
        mock_duration.return_value = 10.0
        mock_extract.return_value = b"frame_data"

        sampler = Sampler(interval_sec=2.0)
        frames = list(sampler.extract_frames("/path/to/video.ts"))

        # With 10 second video and 2 second interval:
        # Frames at: 0, 2, 4, 6, 8 = 5 frames
        assert len(frames) == 5
        assert all(f == b"frame_data" for f in frames)

    @patch.object(Sampler, "get_video_duration")
    @patch.object(Sampler, "extract_frame_at_timestamp")
    def test_extract_frames_skips_failed_frames(self, mock_extract, mock_duration):
        """Test that failed frame extractions are skipped."""
        mock_duration.return_value = 6.0
        # First frame fails, rest succeed
        # Frames at: 0, 2, 4 (not 6, since 6 >= duration)
        mock_extract.side_effect = [None, b"frame1", b"frame2"]

        sampler = Sampler(interval_sec=2.0)
        frames = list(sampler.extract_frames("/path/to/video.ts"))

        # 2 successful frames out of 3 attempts (0, 2, 4 seconds, 6 is not < 6)
        assert len(frames) == 2

    @patch.object(Sampler, "get_video_duration")
    def test_extract_frames_duration_failure(self, mock_duration):
        """Test handling when video duration cannot be determined."""
        mock_duration.return_value = None

        sampler = Sampler()
        frames = list(sampler.extract_frames("/path/to/video.ts"))

        assert frames == []

    @patch.object(Sampler, "get_video_duration")
    @patch.object(Sampler, "extract_frame_at_timestamp")
    def test_extract_frames_with_cancellation(self, mock_extract, mock_duration):
        """Test frame extraction can be cancelled."""
        mock_duration.return_value = 100.0
        mock_extract.return_value = b"frame_data"

        sampler = Sampler(interval_sec=2.0)
        cancel_event = Mock()
        cancel_event.is_set.side_effect = [False, False, True]  # Cancel after 2 frames

        frames = list(sampler.extract_frames(
            "/path/to/video.ts",
            cancel_event=cancel_event
        ))

        assert len(frames) == 2

    @patch.object(Sampler, "get_video_duration")
    @patch.object(Sampler, "extract_frame_at_timestamp")
    def test_extract_frames_respects_interval(self, mock_extract, mock_duration):
        """Test that frames are extracted at correct intervals."""
        mock_duration.return_value = 10.0
        mock_extract.return_value = b"data"

        sampler = Sampler(interval_sec=3.0)
        list(sampler.extract_frames("/path/to/video.ts"))

        # Should extract at 0, 3, 6, 9 seconds
        timestamps = [call[0][1] for call in mock_extract.call_args_list]
        assert timestamps == [0.0, 3.0, 6.0, 9.0]


class TestSamplerFFmpegCommands:
    """Tests for FFmpeg command construction."""

    @patch("src.sampler.sampler.subprocess.run")
    def test_ffmpeg_frame_output_format(self, mock_run):
        """Test that ffmpeg outputs frames in the correct format."""
        mock_run.return_value = Mock(stdout=b"data", returncode=0)

        sampler = Sampler()
        sampler.extract_frame_at_timestamp("/path/to/video.ts", 5.0)

        cmd = mock_run.call_args[0][0]
        # Should output to stdout in image format
        assert "-f" in cmd
        assert "pipe:1" in cmd or "-" in cmd

    @patch("src.sampler.sampler.subprocess.run")
    def test_ffmpeg_uses_fast_seeking(self, mock_run):
        """Test that ffmpeg uses fast seeking (-ss before -i)."""
        mock_run.return_value = Mock(stdout=b"data", returncode=0)

        sampler = Sampler()
        sampler.extract_frame_at_timestamp("/path/to/video.ts", 5.0)

        cmd = mock_run.call_args[0][0]
        # -ss should come before -i for fast seeking
        ss_index = cmd.index("-ss")
        i_index = cmd.index("-i")
        assert ss_index < i_index
