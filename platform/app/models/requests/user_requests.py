"""Request schemas for student and teacher CRUD endpoints — snake_case only."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, model_validator


class StudentCreateRequest(BaseModel):
    name: str
    phone_number: str


class StudentUpdateRequest(BaseModel):
    name: str | None = None
    phone_number: str | None = None


class TeacherAssignment(BaseModel):
    board: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] | None = None
    grades: list[Annotated[int, Field(ge=1, le=12)]] = Field([], max_length=12)
    subjects: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]] = Field([], max_length=20)

    @model_validator(mode="after")
    def _grades_with_subjects(self) -> TeacherAssignment:
        if bool(self.grades) != bool(self.subjects):
            raise ValueError("Give at least one grade and one subject, or leave both empty.")
        return self


class TeacherUpdateRequest(TeacherAssignment):
    name: str | None = None
    phone_number: str | None = None
    password: str | None = None
