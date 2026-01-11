"""Detector module for YOLO-based person detection."""
import io
from dataclasses import dataclass
from typing import Optional

from PIL import Image
from ultralytics import YOLO


@dataclass
class DetectionResult:
    """Result of person detection."""

    has_person: bool
    confidence: float = 0.0


class Detector:
    """YOLO-based person detector."""

    # Person class ID in COCO dataset
    person_class_id: int = 0

    def __init__(
        self,
        confidence_threshold: float = 0.5,
        model_name: str = "yolo11n.pt",
    ):
        """Initialize the detector.

        Args:
            confidence_threshold: Minimum confidence for detection.
            model_name: Name of the YOLO model to use.
        """
        self.confidence_threshold = confidence_threshold
        self.model = YOLO(model_name)

    def detect_person(self, frame_data: bytes) -> DetectionResult:
        """Detect if a person is present in the frame.

        Args:
            frame_data: Image data as bytes (JPEG format).

        Returns:
            DetectionResult with detection status and confidence.
        """
        try:
            # Load image from bytes
            image = Image.open(io.BytesIO(frame_data))

            # Run inference
            results = self.model(image, verbose=False)

            if not results or not results[0].boxes:
                return DetectionResult(has_person=False, confidence=0.0)

            # Find person detections
            max_confidence = 0.0

            for box in results[0].boxes:
                class_id = int(box.cls.cpu().numpy()[0])
                confidence = float(box.conf.cpu().numpy()[0])

                if class_id == self.person_class_id:
                    max_confidence = max(max_confidence, confidence)

            # Check if confidence meets threshold
            if max_confidence >= self.confidence_threshold:
                return DetectionResult(has_person=True, confidence=max_confidence)

            return DetectionResult(has_person=False, confidence=max_confidence)

        except Exception:
            return DetectionResult(has_person=False, confidence=0.0)

    def has_person(self, frame_data: bytes) -> bool:
        """Check if a person is present in the frame.

        Convenience method that returns just the boolean result.

        Args:
            frame_data: Image data as bytes.

        Returns:
            True if a person is detected with sufficient confidence.
        """
        return self.detect_person(frame_data).has_person
