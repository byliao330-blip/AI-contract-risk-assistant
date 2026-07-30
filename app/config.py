from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    INFIN_API_URL: str = "https://app.infinisynapse.cn"
    INFIN_API_KEY: str = ""
    INFIN_KNOWLEDGE_BASES: List[str] = ["CC_Risk_Knowledge"]
    MAX_FILE_SIZE_MB: int = 10
    LLM_TIMEOUT: int = 60

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
    )


settings = Settings()
