from pydantic import BaseModel, Field
from typing import Literal


class LoginRequest(BaseModel):
    badge_id: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=200)


class CreateOfficerRequest(BaseModel):
    badge_id: str | None = Field(default=None, max_length=64)
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=200)
    role: Literal["admin", "supervisor", "officer"] = "officer"


class ReviewRequest(BaseModel):
    status: Literal["verified", "escalated", "needs_more_evidence"]
    note: str | None = Field(default=None, max_length=1000)
