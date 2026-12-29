from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Database của hệ thống (user, connection đã lưu)
    database_url: str
    jwt_secret: str
    encryption_key: str
    token_hours: int = 8
    cookie_secure: bool = False

    admin_username: str = "admin"
    admin_password: str

    openai_api_key: str = ""
    openai_model: str = "gpt-5.4-mini"
    openai_base_url: str = ""

    # Dữ liệu mẫu cho Trang chủ (để trống demo_db_name để tắt)
    demo_db_name: str = "cybersoft_demo"
    demo_reader_password: str = ""

    # Khi chạy trong Docker: "localhost" người dùng nhập sẽ được đổi sang giá trị này
    localhost_alias: str = ""

    max_rows: int = 500
    query_timeout_seconds: int = 30
    # Mỗi câu hỏi gọi OpenAI nhiều lần nên cần giới hạn theo user
    query_rate_per_minute: int = 10


@lru_cache
def get_settings() -> Settings:
    return Settings()
