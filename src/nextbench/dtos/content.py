"""Validated public content commands and portable backups."""

from datetime import date
from typing import Annotated, Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator

Stage = Literal[
    "Improving",
    "Stable",
    "Pre-release",
    "Incubator",
    "On deck",
    "Considering",
    "Tooling",
]
Visibility = Literal["private", "summary", "full"]
Name = Annotated[str, Field(min_length=1, max_length=200)]
Text = Annotated[str, Field(min_length=1, max_length=500)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def reject_blank(cls, value, info):
        if isinstance(value, str) and "\x00" in value:
            raise ValueError("Text must not contain NUL characters")
        if info.field_name in {"name", "text"} and isinstance(value, str):
            if not value.strip():
                raise ValueError("Text must not be blank")
            return value.strip()
        return value


def valid_url(value: str | None) -> str | None:
    if not value:
        return None
    parsed = urlsplit(value)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or any(ord(c) < 33 for c in value)
    ):
        raise ValueError("Use an HTTP(S) URL without credentials")
    return value


def monday(value: str) -> str:
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value or parsed.weekday() != 0:
        raise ValueError("Week must be an ISO Monday date")
    return value


def timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("Unknown IANA timezone") from exc
    return value


class ProjectFields(Input):
    name: Name | None = None
    stage: Stage | None = None
    summary: str | None = Field(default=None, max_length=4000)
    repository_url: str | None = Field(default=None, max_length=2048)
    direction: str | None = Field(default=None, max_length=50000)
    notes: str | None = Field(default=None, max_length=50000)
    visibility: Visibility | None = None
    _url = field_validator("repository_url")(valid_url)

    @field_validator(
        "name", "stage", "summary", "direction", "notes", "visibility", mode="before"
    )
    @classmethod
    def nonnull(cls, value):
        if value is None:
            raise ValueError("Field cannot be null")
        return value


class CreateProject(Input):
    name: Name
    stage: Stage = "Incubator"
    summary: str = Field(default="", max_length=4000)
    repository_url: str | None = Field(default=None, max_length=2048)
    direction: str = Field(default="", max_length=50000)
    notes: str = Field(default="", max_length=50000)
    visibility: Visibility = "private"
    _url = field_validator("repository_url")(valid_url)


class UpdateProject(Input):
    project_id: str
    fields: ProjectFields


class DeleteProject(Input):
    project_id: str
    confirm: Literal[True]


class MoveProject(Input):
    project_id: str
    before_project_id: str | None = None
    direction: Literal["up", "down"] | None = None


class StepFields(Input):
    text: Text | None = None
    due_on: str | None = None
    completed: bool | None = None

    @field_validator("due_on")
    @classmethod
    def valid_date(cls, value):
        if value is not None and date.fromisoformat(value).isoformat() != value:
            raise ValueError("Use an ISO date")
        return value

    @field_validator("text", "completed", mode="before")
    @classmethod
    def nonnull(cls, value):
        if value is None:
            raise ValueError("Field cannot be null")
        return value


class AddStep(Input):
    project_id: str
    text: Text
    due_on: str | None = None
    _date = field_validator("due_on")(StepFields.valid_date.__func__)


class UpdateStep(Input):
    step_id: str
    fields: StepFields


class DeleteStep(Input):
    step_id: str
    confirm: Literal[True]


class GoalFields(Input):
    text: Text | None = None
    project_id: str | None = Field(default=None, min_length=1, max_length=100)
    completed: bool | None = None
    _nonnull = field_validator("text", "completed", mode="before")(
        StepFields.nonnull.__func__
    )


class CreateGoal(Input):
    week_start_on: str
    text: Text
    project_id: str | None = Field(default=None, min_length=1, max_length=100)
    _week = field_validator("week_start_on")(monday)


class UpdateGoal(Input):
    goal_id: str
    fields: GoalFields


class DeleteGoal(Input):
    goal_id: str
    confirm: Literal[True]


class MoveGoal(Input):
    goal_id: str
    before_goal_id: str | None = None


class CarryForward(Input):
    goal_ids: list[str] = Field(min_length=1, max_length=1000)
    week_start_on: str
    _week = field_validator("week_start_on")(monday)


class UpdateSettings(Input):
    time_zone: str
    _zone = field_validator("time_zone")(timezone)


class BackupStep(Input):
    id: str = Field(min_length=1, max_length=100)
    text: Text
    due_on: str | None = None
    completed_at: int | None = Field(default=None, ge=0, le=2**63 - 1, strict=True)
    _date = field_validator("due_on")(StepFields.valid_date.__func__)


class BackupProject(CreateProject):
    id: str = Field(min_length=1, max_length=100)
    next_steps: list[BackupStep] = Field(max_length=1000)


class BackupGoal(CreateGoal):
    id: str = Field(min_length=1, max_length=100)
    completed_at: int | None = Field(default=None, ge=0, le=2**63 - 1, strict=True)


class Backup(Input):
    format: Literal["nextbench-portfolio-v1"]
    exported_at: int = Field(ge=0)
    time_zone: str
    projects: list[BackupProject] = Field(max_length=1000)
    project_order: list[str] = Field(max_length=1000)
    weekly_goals: list[BackupGoal]
    _zone = field_validator("time_zone")(timezone)


class ImportReplace(Input):
    backup: Backup
    digest: str
    confirm: Literal[True]


COMMANDS: dict[str, type[Input]] = {
    "create_project": CreateProject,
    "update_project": UpdateProject,
    "delete_project": DeleteProject,
    "move_project": MoveProject,
    "add_step": AddStep,
    "update_step": UpdateStep,
    "delete_step": DeleteStep,
    "create_goal": CreateGoal,
    "update_goal": UpdateGoal,
    "delete_goal": DeleteGoal,
    "move_goal": MoveGoal,
    "carry_forward": CarryForward,
    "update_settings": UpdateSettings,
    "import_replace": ImportReplace,
}
