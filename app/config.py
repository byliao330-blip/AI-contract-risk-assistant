from typing import List, Any

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    INFIN_API_URL: str = "https://app.infinisynapse.cn"
    INFIN_API_KEY: str = ""
    INFIN_KNOWLEDGE_BASES: List[str] = ["CC_Risk_Knowledge"]
    MAX_FILE_SIZE_MB: int = 10
    LLM_TIMEOUT: int = 60

    @field_validator("INFIN_KNOWLEDGE_BASES", mode="before")
    @classmethod
    def parse_knowledge_bases(cls, v: Any) -> List[str]:
        if isinstance(v, str):
            return [item.strip() for item in v.split(",") if item.strip()]
        return v

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
    )


settings = Settings()
