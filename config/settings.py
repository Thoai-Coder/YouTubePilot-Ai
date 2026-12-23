from pathlib import Path
from pydantic import SecretStr

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    assessment_temperature: float = 0.1
    assessment_max_tokens: int = 32768
    assessment_thinking_level: str = "LOW"
    evidence_batch_size: int = 5
    evidence_max_tokens: int = 32768
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "YouTubePilot AI"
    app_env: str = "development"
    app_version: str = "0.1.0"
    debug: bool = True
    log_level: str = "INFO"
    timezone: str = "Asia/Ho_Chi_Minh"

    # Content
    content_language: str = "vi-VN"
    min_duration: int = 360
    max_duration: int = 900
    default_duration: int = 600

    # Video
    video_width: int = 1920
    video_height: int = 1080
    video_fps: int = 30
    video_codec: str = "libx264"
    video_preset: str = "fast"
    video_crf: int = 23
    video_pixel_format: str = "yuv420p"

    # Audio
    audio_codec: str = "aac"
    audio_bitrate: str = "192k"
    audio_sample_rate: int = 48000

    # Database
    database_path: Path = Path("storage/youtubepilot.db")

    # FFmpeg
    ffmpeg_path: str = "ffmpeg"
    ffprobe_path: str = "ffprobe"

        # LLM Provider
    llm_provider: str = "gemini"
    llm_temperature: float = 0.7
    llm_max_tokens: int = 8192
    normalization_max_tokens: int = 32768
    normalization_thinking_level: str = "LOW"
    llm_timeout: int = 120
    llm_max_retries: int = 3

    # Google Gemini
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = ""

    @model_validator(mode="after")
    def validate_duration(self):
        if not (
            0 < self.min_duration
            <= self.default_duration
            <= self.max_duration
        ):
            raise ValueError("Invalid video duration configuration")
        return self

    @property
    def base_dir(self) -> Path:
        return BASE_DIR

    @property
    def storage_dir(self) -> Path:
        return BASE_DIR / "storage"

    @property
    def logs_dir(self) -> Path:
        return BASE_DIR / "logs"

    @property
    def database_file(self) -> Path:
        return BASE_DIR / self.database_path


settings = Settings()