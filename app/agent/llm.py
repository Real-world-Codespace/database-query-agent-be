from langchain_openai import ChatOpenAI

from ..config import get_settings


def get_llm() -> ChatOpenAI:
    settings = get_settings()
    if not settings.openai_api_key:
        raise RuntimeError("Chưa cấu hình OPENAI_API_KEY trong backend/.env")
    # Không đặt temperature: một số model (dòng GPT-5) chỉ chấp nhận giá trị mặc định
    return ChatOpenAI(
        model=settings.openai_model,
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url or None,
        timeout=60,
        max_retries=2,
    )
