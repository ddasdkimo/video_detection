"""Application configuration."""
from dataclasses import dataclass, field
from typing import Optional
import os


@dataclass
class Config:
    """Application configuration with defaults."""

    # Paths
    data_path: str = "/data"
    output_path: str = "/output"

    # Detection settings
    confidence_threshold: float = 0.5
    sample_interval_sec: float = 2.0

    # Worker settings
    max_workers: int = 10

    # Model settings
    model_name: str = "yolo11n.pt"

    @classmethod
    def from_env(cls) -> "Config":
        """Create config from environment variables."""
        return cls(
            data_path=os.getenv("DATA_PATH", "/data"),
            output_path=os.getenv("OUTPUT_PATH", "/output"),
            confidence_threshold=float(os.getenv("CONFIDENCE_THRESHOLD", "0.5")),
            sample_interval_sec=float(os.getenv("SAMPLE_INTERVAL_SEC", "2.0")),
            max_workers=int(os.getenv("MAX_WORKERS", "10")),
            model_name=os.getenv("MODEL_NAME", "yolo11n.pt"),
        )


# Global config instance
_config: Optional[Config] = None


def get_config() -> Config:
    """Get the global config instance."""
    global _config
    if _config is None:
        _config = Config.from_env()
    return _config


def set_config(config: Config) -> None:
    """Set the global config instance (for testing)."""
    global _config
    _config = config
