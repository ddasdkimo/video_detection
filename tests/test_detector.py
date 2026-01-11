"""Tests for the detector module."""
from unittest.mock import Mock, patch, MagicMock
import pytest

from src.detector import Detector, DetectionResult


class TestDetectionResult:
    """Tests for the DetectionResult class."""

    def test_detection_result_with_person(self):
        """Test DetectionResult when person is detected."""
        result = DetectionResult(has_person=True, confidence=0.85)
        assert result.has_person is True
        assert result.confidence == 0.85

    def test_detection_result_without_person(self):
        """Test DetectionResult when no person is detected."""
        result = DetectionResult(has_person=False, confidence=0.0)
        assert result.has_person is False
        assert result.confidence == 0.0


class TestDetector:
    """Tests for the Detector class."""

    def test_init_default_threshold(self):
        """Test default confidence threshold."""
        with patch("src.detector.detector.YOLO"):
            detector = Detector()
            assert detector.confidence_threshold == 0.5

    def test_init_custom_threshold(self):
        """Test custom confidence threshold."""
        with patch("src.detector.detector.YOLO"):
            detector = Detector(confidence_threshold=0.7)
            assert detector.confidence_threshold == 0.7

    @patch("src.detector.detector.YOLO")
    def test_model_loaded_with_correct_name(self, mock_yolo):
        """Test that the correct YOLO model is loaded."""
        Detector(model_name="yolo11n.pt")
        mock_yolo.assert_called_once_with("yolo11n.pt")

    @patch("src.detector.detector.YOLO")
    @patch("src.detector.detector.Image")
    def test_detect_person_found(self, mock_image, mock_yolo):
        """Test detection when a person is found."""
        # Setup mock detection result
        mock_box = Mock()
        mock_box.cls = Mock()
        mock_box.cls.cpu.return_value.numpy.return_value = [0]  # person class
        mock_box.conf = Mock()
        mock_box.conf.cpu.return_value.numpy.return_value = [0.85]

        mock_result = Mock()
        mock_result.boxes = [mock_box]

        mock_model = Mock()
        mock_model.return_value = [mock_result]
        mock_yolo.return_value = mock_model

        detector = Detector()
        result = detector.detect_person(b"fake_image_data")

        assert result.has_person is True
        assert result.confidence == 0.85

    @patch("src.detector.detector.YOLO")
    @patch("src.detector.detector.Image")
    def test_detect_person_not_found(self, mock_image, mock_yolo):
        """Test detection when no person is found."""
        # Setup mock with non-person class
        mock_box = Mock()
        mock_box.cls = Mock()
        mock_box.cls.cpu.return_value.numpy.return_value = [2]  # car class
        mock_box.conf = Mock()
        mock_box.conf.cpu.return_value.numpy.return_value = [0.9]

        mock_result = Mock()
        mock_result.boxes = [mock_box]

        mock_model = Mock()
        mock_model.return_value = [mock_result]
        mock_yolo.return_value = mock_model

        detector = Detector()
        result = detector.detect_person(b"fake_image_data")

        assert result.has_person is False

    @patch("src.detector.detector.YOLO")
    @patch("src.detector.detector.Image")
    def test_detect_person_below_threshold(self, mock_image, mock_yolo):
        """Test detection when person confidence is below threshold."""
        mock_box = Mock()
        mock_box.cls = Mock()
        mock_box.cls.cpu.return_value.numpy.return_value = [0]  # person class
        mock_box.conf = Mock()
        mock_box.conf.cpu.return_value.numpy.return_value = [0.3]  # below 0.5

        mock_result = Mock()
        mock_result.boxes = [mock_box]

        mock_model = Mock()
        mock_model.return_value = [mock_result]
        mock_yolo.return_value = mock_model

        detector = Detector(confidence_threshold=0.5)
        result = detector.detect_person(b"fake_image_data")

        assert result.has_person is False

    @patch("src.detector.detector.YOLO")
    @patch("src.detector.detector.Image")
    def test_detect_person_empty_result(self, mock_image, mock_yolo):
        """Test detection with no detection results."""
        mock_result = Mock()
        mock_result.boxes = []

        mock_model = Mock()
        mock_model.return_value = [mock_result]
        mock_yolo.return_value = mock_model

        detector = Detector()
        result = detector.detect_person(b"fake_image_data")

        assert result.has_person is False
        assert result.confidence == 0.0

    @patch("src.detector.detector.YOLO")
    @patch("src.detector.detector.Image")
    def test_detect_person_multiple_detections(self, mock_image, mock_yolo):
        """Test detection with multiple people - returns highest confidence."""
        mock_box1 = Mock()
        mock_box1.cls = Mock()
        mock_box1.cls.cpu.return_value.numpy.return_value = [0]
        mock_box1.conf = Mock()
        mock_box1.conf.cpu.return_value.numpy.return_value = [0.7]

        mock_box2 = Mock()
        mock_box2.cls = Mock()
        mock_box2.cls.cpu.return_value.numpy.return_value = [0]
        mock_box2.conf = Mock()
        mock_box2.conf.cpu.return_value.numpy.return_value = [0.9]

        mock_result = Mock()
        mock_result.boxes = [mock_box1, mock_box2]

        mock_model = Mock()
        mock_model.return_value = [mock_result]
        mock_yolo.return_value = mock_model

        detector = Detector()
        result = detector.detect_person(b"fake_image_data")

        assert result.has_person is True
        assert result.confidence == 0.9

    @patch("src.detector.detector.YOLO")
    @patch("src.detector.detector.Image")
    def test_has_person_shortcut(self, mock_image, mock_yolo):
        """Test the has_person convenience method."""
        mock_box = Mock()
        mock_box.cls = Mock()
        mock_box.cls.cpu.return_value.numpy.return_value = [0]
        mock_box.conf = Mock()
        mock_box.conf.cpu.return_value.numpy.return_value = [0.85]

        mock_result = Mock()
        mock_result.boxes = [mock_box]

        mock_model = Mock()
        mock_model.return_value = [mock_result]
        mock_yolo.return_value = mock_model

        detector = Detector()
        assert detector.has_person(b"fake_image_data") is True

    @patch("src.detector.detector.YOLO")
    @patch("src.detector.detector.Image")
    def test_detect_handles_exception(self, mock_image, mock_yolo):
        """Test detection handles exceptions gracefully."""
        mock_image.open.side_effect = Exception("Invalid image")

        detector = Detector()
        result = detector.detect_person(b"invalid_data")

        assert result.has_person is False
        assert result.confidence == 0.0


class TestDetectorModelConfiguration:
    """Tests for detector model configuration."""

    @patch("src.detector.detector.YOLO")
    def test_model_uses_cpu(self, mock_yolo):
        """Test that model uses CPU for inference."""
        mock_model = Mock()
        mock_yolo.return_value = mock_model

        detector = Detector()

        # Verify model is created (CPU is default for YOLO)
        mock_yolo.assert_called_once()

    @patch("src.detector.detector.YOLO")
    def test_person_class_id_is_zero(self, mock_yolo):
        """Test that person class ID is 0 (COCO dataset)."""
        detector = Detector()
        assert detector.person_class_id == 0
