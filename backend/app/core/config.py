from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Database
    DATABASE_URL: str = "sqlite:///./cms.db"

    # JWT
    SECRET_KEY: str = "change-me-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # App
    APP_TITLE: str = "Simple CMS"
    APP_VERSION: str = "0.1.0"
    DEBUG: bool = False

    # File storage
    UPLOAD_DIR: str = "./uploads"

    # Email (disabled by default in dev)
    EMAIL_ENABLED: bool = False
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    EMAIL_FROM: str = "noreply@cms.local"

    # eSign — Leegality (India)
    LEEGALITY_API_KEY: str = ""
    LEEGALITY_BASE_URL: str = "https://api.leegality.com"

    # eSign — DocuSign (Global)
    DOCUSIGN_INTEGRATION_KEY: str = ""
    DOCUSIGN_ACCOUNT_ID: str = ""
    DOCUSIGN_PRIVATE_KEY: str = ""

    # Frontend (for external sign links)
    FRONTEND_BASE_URL: str = "http://localhost:3000"


settings = Settings()
