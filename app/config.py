from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    port: int = 8000
    public_base_url: str = ""

    telegram_bot_token: str = ""
    telegram_webhook_secret: str = ""

    database_url: str = "sqlite:///./guardian.db"

    nvidia_api_key: str = ""
    nvidia_base_url: str = "https://integrate.api.nvidia.com/v1"
    nvidia_model: str = "nvidia/llama-3.1-nemotron-ultra-253b-v1"

    secondary_ai_api_key: str = ""
    secondary_ai_base_url: str = ""
    secondary_ai_model: str = ""

    ai_enabled: bool = True
    warn_threshold: float = 0.72
    delete_threshold: float = 0.86
    mute_threshold: float = 0.94
    warnings_before_mute: int = 3
    ban_hours: int = 24
    mute_minutes: int = 10
    max_message_chars: int = 3500

    virustotal_api_key: str = ""
    vision_api_key: str = ""
    vision_base_url: str = ""
    vision_model: str = ""
    redis_url: str = ""
    dashboard_token: str = ""
    monitor_alert_webhook: str = ""
    scheduled_reports_enabled: bool = True
    daily_report_hour_utc: int = 8
    weekly_report_weekday: int = 0

settings = Settings()
