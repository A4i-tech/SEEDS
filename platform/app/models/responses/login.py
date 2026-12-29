"""Request schemas for student and teacher CRUD endpoints — snake_case only."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveInt

from app.models.classroom import Classroom
from app.models.user import User


class LoginResponse(BaseModel):
    token: str
    user: dict[str, Any]
    expires_in: PositiveInt


class MessageResponse(BaseModel):
    message: str


class TokenResponse(BaseModel):
    access_token: str
    expires_in: PositiveInt
    token_type: Literal["Bearer"] = "Bearer"


class AggregatorTokenResponse(TokenResponse):
    refresh_token: str


class JourneyClass(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    board: str
    grade: int = Field(alias="class")
    medium: str
    subject: str
    section: str


class JourneyTeacherProfile(BaseModel):
    language: str | None = None
    classes: list[JourneyClass] = []


class JourneyUser(BaseModel):
    id: str
    name: str
    phone: str
    profile: dict[str, JourneyTeacherProfile] = {}


class JourneyGrant(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    permission: str = "agentic.journey.use"
    scope_type: str = Field("SCHOOL", alias="scopeType")
    dep: str


class JourneyData(BaseModel):
    user: JourneyUser
    permissions: list[JourneyGrant]
    token: str | None = None

    @classmethod
    def from_domain(cls, user: User, classes: list[Classroom], token: str | None = None) -> JourneyData:
        return cls(
            user=JourneyUser(
                id=user.id, name=user.name, phone=user.phone or user.email,
                profile={"teacher": JourneyTeacherProfile(
                    language=user.language_preference,
                    classes=[
                        JourneyClass(
                            board=c.board, grade=c.grade, medium=c.medium,
                            subject=c.subject, section=c.section,
                        )
                        for c in classes
                        if c.grade and c.subject and c.board and c.medium
                    ],
                )},
            ),
            permissions=[JourneyGrant(dep=user.school_id)],
            token=token,
        )


class JourneyResponse(BaseModel):
    success: bool = True
    data: JourneyData | None = None
