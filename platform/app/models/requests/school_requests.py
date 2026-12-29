"""Request schemas and create DTOs for school and classroom endpoints."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.classroom import ClassText, Section


class SchoolCreateRequest(BaseModel):
    name: str
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def strip_email(cls, value: str) -> str:
        return value.strip()


class SchoolUpdateRequest(BaseModel):
    name: str | None = None
    email: str | None = None
    password: str | None = None

    @field_validator("email")
    @classmethod
    def strip_email(cls, value: str | None) -> str | None:
        return value and value.strip()


class TeacherTransferRequest(BaseModel):
    teacher_id: str
    target_school_id: str


class SchoolAnalyticsRequest(BaseModel):
    start_date: str
    end_date: str


class ClassroomUpsertRequest(BaseModel):
    id: str | None = None
    name: str | None = None
    students: list[str] = Field(default_factory=list)
    leaders: list[str] = Field(default_factory=list)
    content_ids: list[str] = Field(default_factory=list)
    grade: int | None = Field(None, ge=1, le=12)
    section: Section
    subject: ClassText | None = None
    board: ClassText | None = None
    medium: ClassText | None = None
    facilities: list[str] = Field(default_factory=list)

    model_config = {"populate_by_name": True}

    @model_validator(mode="after")
    def _require_name_and_students(self) -> ClassroomUpsertRequest:
        """Required on create. On update, checked only when sent."""
        create = not self.id
        if (create or "name" in self.model_fields_set) and not (self.name or "").strip():
            raise ValueError("name is required")
        if (create or "students" in self.model_fields_set) and not self.students:
            raise ValueError("at least one student is required")
        return self

    @model_validator(mode="after")
    def _require_class_identity_together(self) -> ClassroomUpsertRequest:
        group = ("grade", "subject", "board", "medium")
        sent = self.model_fields_set.intersection(group)
        if sent and (len(sent) < len(group) or len({getattr(self, f) is None for f in group}) > 1):
            raise ValueError("enter grade, subject, board and medium together, or clear all four")
        return self


class ClassroomCreate(BaseModel):
    """Snake_case create DTO — model_dump() writes correct DB keys directly."""

    school_id: str
    name: str
    teacher: str
    students: list[str] = Field(default_factory=list)
    leaders: list[str] = Field(default_factory=list)
    content_ids: list[str] = Field(default_factory=list)
    grade: int | None = Field(None, ge=1, le=12)
    section: Section
    subject: str | None = None
    board: str | None = None
    medium: str | None = None
    facilities: list[str] = Field(default_factory=list)


class SchoolCreate(BaseModel):
    """Snake_case create DTO — model_dump() writes correct DB keys directly."""

    tenant_id: str
    name: str
    email: str
    password: str | None = None
    is_active: bool = True
