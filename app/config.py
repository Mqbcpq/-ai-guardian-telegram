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
    mute_minutes: int = 10
    max_message_chars: int = 3500

settings = Settings()
