from typing import Optional

from pydantic import BaseModel, model_validator


class AnalyzeRequest(BaseModel):
    text: Optional[str] = None

    @model_validator(mode="after")
    def check_content(self):
        has_text = self.text and len(self.text.strip()) >= 10
        if not has_text:
            raise ValueError("合同内容不能为空或过短。")
        return self


class ErrorResponse(BaseModel):
    error: str
    detail: Optional[str] = None
    suggestion: Optional[str] = None
