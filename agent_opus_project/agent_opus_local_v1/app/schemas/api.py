from __future__ import annotations

from typing import Any, Dict, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.utils.security import validate_job_id


class JobRequest(BaseModel):
    model_config = ConfigDict(strict=True)

    niche: str = Field(default="general news")
    target_platform: str = Field(default="youtube_shorts")
    duration_seconds: int = Field(default=60, ge=20, le=600)
    tone: str = Field(default="documentary")
    language_code: str = Field(default="en-US")
    force_topic: Optional[str] = None
    resume_job_id: Optional[str] = None

    @field_validator("resume_job_id")
    @classmethod
    def validate_resume_job_id(cls, value: Optional[str]) -> Optional[str]:
        if value is not None:
            return validate_job_id(value)
        return value


class AgentRunRequest(BaseModel):
    model_config = ConfigDict(strict=True)

    payload: Dict[str, Any]
