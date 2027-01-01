
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_mode: Literal["api", "consumer", "all"] = "all"
    remediation_workers: int = Field(default=1, ge=1)
    env: Literal["development", "staging", "production"] = "development"
    version: str = "0.1.0"
    port: int = 8000

    first_party_site_ids: str = ""

    db_connection: str = Field(default="", repr=False)  # backend-server legacy name
    mongo_db_connection_string: str = Field(default="", repr=False)
    mongo_max_pool_size: int = 50

    secret_key: str = Field(default="", repr=False)
    auth_type: Literal["jwt", "firebase"] = "jwt"
    jwt_expires_in: str = "1h"
    password_salt_rounds: int = 10

    website_extract_max_bytes: int = 5_000_000
    audit_log_page_default: int = 100
    audit_log_page_max: int = 500
    audit_log_post_max: int = 100

    refresh_token_expires_in: str = "30d"
    refresh_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    refresh_cookie_secure: bool = True

    content_aggregator_access_token_expires_in: str = "15m"
    content_aggregator_refresh_token_expires_in: str = "30d"

    # Firebase (only used when auth_type == "firebase")
    firebase_api_key: str = Field(default="", repr=False)
    firebase_service_account: str = Field(default="", repr=False)

    vonage_api_key: str = Field(default="", repr=False)
    vonage_api_secret: str = Field(default="", repr=False)
    vonage_conference_application_id: str = ""
    vonage_ivr_application_id: str = ""
    vonage_conference_application_private_key64: str = Field(default="", repr=False)
    vonage_ivr_application_private_key64: str = Field(default="", repr=False)
    vonage_number: str = ""
    vonage_call_timeout_seconds: float = 30.0

    azure_speech_key: str = Field(default="", repr=False)
    azure_speech_region: str = ""
    azure_speech_resource_id: str = ""
    # Legacy env names from JS (TTS_SUBSCRIPTION_KEY, TTS_REGION)
    tts_subscription_key: str = Field(default="", repr=False)
    tts_region: str = ""

    tts_provider: str = "azure"
    tts_base_url: str = ""
    tts_api_key: str = Field(default="", repr=False)
    tts_model: str = ""
    tts_voice: str = ""

    storage_backend: Literal["azure", "s3"] = "azure"
    s3_endpoint_url: str = ""
    s3_public_endpoint_url: str = ""
    s3_access_key_id: str = Field(default="", repr=False)
    s3_secret_access_key: str = Field(default="", repr=False)
    s3_region: str = "us-east-1"
    s3_bucket_name: str = ""
    azure_blob_sas_enabled: bool = True
    azure_storage_account_name: str = ""
    azure_storage_account_key: str = Field(default="", repr=False)
    azure_storage_connection_string: str = Field(default="", repr=False)
    max_upload_file_bytes: int = 5 * 1024 * 1024
    azure_storage_container: str = "seedsstagingblob"
    accountkey: str = Field(default="", repr=False)

    audio_capture_enabled: bool = False
    audio_capture_upload_to_azure: bool = False
    audio_capture_container: str = "seedsstagingblob"
    audio_capture_blob_prefix: str = "audio-recording"
    audio_capture_format: str = "wav"
    audio_capture_delete_local_after_upload: bool = False
    audio_capture_dir: str = "/tmp/conference-audio-capture"  # nosec B108 - configurable default, overridden via env
    audio_capture_max_bytes: int = 104_857_600  # 100 MB
    audio_capture_flush_every_bytes: int = 32_768
    audio_capture_sample_rate_hz: int = 8000
    audio_capture_channels: int = 1
    audio_capture_sample_width_bytes: int = 2

    queue_provider: str = "azure_service_bus"
    nats_url: str = "nats://localhost:4222"
    nats_stream: str = "SEEDS"
    nats_ack_wait_seconds: int = Field(default=60, gt=0)
    nats_max_deliveries: int = Field(default=3, gt=0)

    azure_service_bus_connection_string: str = Field(default="", repr=False)
    azure_service_bus_queue_name: str = ""

    applicationinsights_connection_string: str = Field(default="", repr=False)

    redis_url: str = Field(default="", repr=False)
    redis_conference_ttl_seconds: int = 7200
    translation_cache_ttl_seconds: int = Field(default=172800, ge=1)
    translation_memory_batch_size: int = Field(default=200, ge=1)

    openai_api_key: str = Field(default="", repr=False)
    openai_org_id: str = ""
    openai_base_url: str | None = None
    transcription_base_url: str | None = None
    embedding_base_url: str | None = None
    transcription_model: str = "whisper-1"
    embedding_model: str = "text-embedding-3-small"

    @field_validator("openai_base_url", "transcription_base_url", "embedding_base_url", mode="before")
    @classmethod
    def _empty_urls_to_none(cls, v: object) -> object:
        return None if isinstance(v, str) and not v.strip() else v

    mistral_ocr_api_key: str = Field(default="", repr=False)
    mistral_ocr_endpoint: str = ""
    mistral_ocr_model: str = ""

    azure_openai_api_key: str = Field(default="", repr=False)
    azure_openai_endpoint: str = ""
    openai_api_version: str = ""
    default_chat_completion_model: str = ""

    azure_translation_key: str = Field(default="", repr=False)

    langfuse: bool = False
    langfuse_public_key: str = Field(default="", repr=False)
    langfuse_secret_key: str = Field(default="", repr=False)
    langfuse_host: str = ""
    langfuse_record_content: bool = True

    translation_provider: str = "openai"
    translation_base_url: str = ""
    translation_api_key: str = Field(default="", repr=False)
    translation_model: str = ""

    low_confidence_threshold: float = 0.7
    enable_dev_localhost_origin_alias: bool = False

    base_url: str = ""
    ivr_server_url: str = ""
    conf_server_url: str = ""
    events_webhook_ep: str = ""
    websocket_service_url: str = ""

    my_number: str = ""
    call_duration_limit: int = 0
    ivr_daily_listening_limit_seconds: int = 7200
    stale_wait_in_minutes: int = Field(default=60, gt=0)
    default_welcome_language: str = "kn"

    auto_end_timeout_minutes: int = 15
    auto_end_enabled: bool = True

    audio_analysis_enabled: bool = True
    audio_silence_threshold: int = 300
    audio_webrtc_vad_aggressiveness: int = 2
    audio_vad_frame_ms: int = 20
    audio_vad_start_speech_frames: int = 2
    audio_vad_pre_speech_ms: int = 120
    audio_vad_min_speech_ms: int = 200
    audio_vad_silence_flush_ms: int = 400
    audio_vad_overlap_ms: int = 120
    audio_vad_max_segment_sec: float = 12.0
    audio_vad_metrics_log_every_segments: int = 20
    audio_hold_similarity_threshold: float = 0.82
    audio_hold_min_text_chars: int = 6
    audio_transcript_logging_enabled: bool = False
    audio_relay_max_queue: int = 500
    audio_api_timeout_seconds: float = 8.0
    audio_blob_upload_timeout_seconds: float = 30.0
    audio_blob_upload_max_retries: int = 3

    log_level: str = "INFO"
    log_to_file: bool = False
    log_file_path: str = "runtime.log"

    cors_allowed_origins: str = ""

    ws_control_secret: str = Field(default="", repr=False)

    feature_ph: str = ""

    subodha_base_url: str = "https://subodha-lms.visionempowertrust.org"
    subodha_username: str = Field(default="", repr=False)
    subodha_password: str = Field(default="", repr=False)
    subodha_page_size: int = 100
    subodha_page_delay_ms: int = 300
    subodha_course_concurrency: int = 5
    subodha_course_delay_ms: int = 0
    subodha_session_refresh_every: int = 200
    subodha_xblock_concurrency: int = 10
    subodha_xblock_delay_ms: int = 30
    subodha_asset_concurrency: int = 10
    subodha_collection_name: str = "subodhaCourses"
    subodha_jobs_collection_name: str = "subodhaSyncJobs"
    subodha_asset_container: str = "subodha"

    @field_validator("storage_backend", mode="before")
    @classmethod
    def _check_storage_backend(cls, v: object) -> object:
        if v not in ("azure", "s3"):
            raise ValueError(f"STORAGE_BACKEND={v!r} is not supported. Set STORAGE_BACKEND to 'azure' or 's3'.")
        return v

    @model_validator(mode="after")
    def _check_storage_config(self) -> Settings:
        if self.storage_backend == "s3":
            fields = (
                ("S3_ENDPOINT_URL", self.s3_endpoint_url),
                ("S3_ACCESS_KEY_ID", self.s3_access_key_id),
                ("S3_SECRET_ACCESS_KEY", self.s3_secret_access_key),
                ("S3_BUCKET_NAME", self.s3_bucket_name),
            )
            missing = [n for n, val in fields if not val]
            if missing:
                raise ValueError(
                    f"STORAGE_BACKEND=s3 requires {', '.join(missing)}. "
                    "Set them, or set STORAGE_BACKEND=azure."
                )
            self.s3_public_endpoint_url = self.s3_public_endpoint_url or self.s3_endpoint_url
        else:
            conn = self.azure_storage_connection_string
            keys = {part.split("=", 1)[0] for part in conn.split(";") if part}
            if not ({"AccountName", "AccountKey"} <= keys if conn else self.azure_storage_account_name):
                raise ValueError(
                    "STORAGE_BACKEND=azure requires AZURE_STORAGE_CONNECTION_STRING with AccountName and AccountKey, "
                    "or AZURE_STORAGE_ACCOUNT_NAME. Set one of them, or set STORAGE_BACKEND=s3."
                )
        return self

    @property
    def blob_container(self) -> str:
        return self.s3_bucket_name if self.storage_backend == "s3" else self.azure_storage_container

    @field_validator("tts_provider", mode="before")
    @classmethod
    def _check_tts_provider(cls, v: object) -> str:
        value = str(v).strip().lower()
        if value not in ("azure", "openai"):
            raise ValueError(f"TTS_PROVIDER={v!r} is not supported. Set TTS_PROVIDER to 'azure' or 'openai'.")
        return value

    @model_validator(mode="after")
    def _check_tts_config(self) -> Settings:
        if self.tts_provider == "openai":
            fields = (
                ("TTS_MODEL", self.tts_model),
                ("TTS_VOICE", self.tts_voice),
                ("TTS_API_KEY (or OPENAI_API_KEY)", self.tts_api_key or self.openai_api_key),
            )
            missing = [n for n, val in fields if not val]
            if missing:
                raise ValueError(
                    f"TTS_PROVIDER=openai requires {' and '.join(missing)}. "
                    "Set them, or set TTS_PROVIDER=azure."
                )
        elif not self.speech_key or not self.speech_region:
            raise ValueError(
                "TTS_PROVIDER=azure requires AZURE_SPEECH_KEY and AZURE_SPEECH_REGION "
                "(or legacy TTS_SUBSCRIPTION_KEY and TTS_REGION). Set them, or set TTS_PROVIDER=openai."
            )
        return self

    @property
    def speech_key(self) -> str:
        return self.azure_speech_key or self.tts_subscription_key

    @property
    def speech_region(self) -> str:
        return self.azure_speech_region or self.tts_region

    @field_validator("translation_provider")
    @classmethod
    def _check_translation_provider(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in ("azure", "openai"):
            raise ValueError(
                f"TRANSLATION_PROVIDER '{value}' is not supported. Set it to 'azure' or 'openai'."
            )
        return value

    @field_validator("queue_provider")
    @classmethod
    def _check_queue_provider(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in ("nats", "azure_service_bus"):
            raise ValueError(
                f"QUEUE_PROVIDER '{value}' is not supported. Set it to 'nats' or 'azure_service_bus'."
            )
        return value

    @model_validator(mode="after")
    def _check_queue_settings(self) -> Settings:
        if self.queue_provider == "azure_service_bus" and not self.azure_service_bus_connection_string:
            raise ValueError(
                "AZURE_SERVICE_BUS_CONNECTION_STRING is empty. Set it when QUEUE_PROVIDER "
                "is 'azure_service_bus', or set QUEUE_PROVIDER to 'nats'."
            )
        if self.queue_provider == "nats" and not self.nats_url.strip():
            raise ValueError(
                "NATS_URL is empty. Set it to a NATS server URL when QUEUE_PROVIDER is 'nats'."
            )
        if self.queue_provider == "nats" and not self.nats_stream.strip():
            raise ValueError(
                "NATS_STREAM is empty. Set it to a stream name when QUEUE_PROVIDER is 'nats'."
            )
        return self

    @model_validator(mode="after")
    def _check_redis_settings(self) -> Settings:
        if not self.redis_url.strip():
            raise ValueError("REDIS_URL is empty. Set it to a Redis server URL.")
        return self

    @model_validator(mode="after")
    def _check_translation_settings(self) -> Settings:
        if self.translation_provider == "openai" and not self.translation_model:
            raise ValueError(
                "TRANSLATION_MODEL is empty. Set it to a model name when "
                "TRANSLATION_PROVIDER is 'openai', or set TRANSLATION_PROVIDER to 'azure'."
            )
        if self.translation_provider == "azure" and not (self.azure_translation_key and self.tts_region):
            raise ValueError(
                "AZURE_TRANSLATION_KEY and TTS_REGION are required when TRANSLATION_PROVIDER "
                "is 'azure'. Set both, or set TRANSLATION_PROVIDER to 'openai'."
            )
        return self

    @property
    def call_webhook_queue_name(self) -> str:
        return f"call_webhook_{self.azure_service_bus_queue_name}"

    @property
    def dtmf_input_queue_name(self) -> str:
        return f"dtmf_input_{self.azure_service_bus_queue_name}"

    @property
    def call_event_queue_name(self) -> str:
        return f"call_event_{self.azure_service_bus_queue_name}"

    @property
    def sync_jobs_queue_name(self) -> str:
        return f"sync_jobs_{self.azure_service_bus_queue_name}"

    @property
    def effective_mongo_connection_string(self) -> str:
        """Return the first non-empty MongoDB connection string available."""
        return self.mongo_db_connection_string or self.db_connection

    @property
    def azure_translation_region(self) -> str:
        """Azure Translator region, reused from the Azure speech/TTS region."""
        return self.tts_region

    @property
    def translation_effective_base_url(self) -> str:
        return self.translation_base_url or self.openai_base_url or "https://api.openai.com/v1"

    @property
    def translation_effective_api_key(self) -> str:
        return self.translation_api_key or self.openai_api_key


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance. Cached to avoid re-reading .env repeatedly."""
    return Settings()
