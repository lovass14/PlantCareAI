from typing import Literal
from pydantic import BaseModel, Field


class AnalysisResult(BaseModel):
    class_id: Literal["healthy", "spots", "dry"]
    label: str
    confidence: int = Field(ge=0, le=100)
    demo: bool
    low_confidence: bool
    summary: str
    recommendations: list[str]
