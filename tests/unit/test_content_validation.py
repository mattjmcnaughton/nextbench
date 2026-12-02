"""Public command/backup contracts reject ambiguous or lossy content."""

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from nextbench.controllers.content import parse_revision
from nextbench.dtos.content import (
    BackupGoal,
    BackupStep,
    CreateGoal,
    CreateProject,
    StepFields,
)
from nextbench.services.content import preview


def test_dates_urls_text_and_revisions():
    project = CreateProject(name="  Orbit  ", notes="\n  keep spacing\n")
    assert project.name == "Orbit" and project.notes == "\n  keep spacing\n"
    assert StepFields(due_on="2028-02-29").due_on == "2028-02-29"
    for value in ["2027-02-29", "2028-2-29", "2028-02-29T00:00:00Z"]:
        with pytest.raises(ValidationError):
            StepFields(due_on=value)
    for value in [
        "javascript:alert(1)",
        "https://user:secret@example.test",
        "https://exam\nple.test",
    ]:
        with pytest.raises(ValidationError):
            CreateProject(name="X", repository_url=value)
    with pytest.raises(ValidationError):
        CreateGoal(text="X", week_start_on="2026-12-01")
    assert parse_revision('"19"') == 19
    assert parse_revision(None) is None
    for value in ["19", 'W/"19"', '"-1"', "*"]:
        with pytest.raises(HTTPException):
            parse_revision(value)


def test_backup_preview_digest_binds_content_and_exact_order():
    backup = {
        "format": "nextbench-portfolio-v1",
        "exported_at": 0,
        "time_zone": "America/New_York",
        "projects": [],
        "project_order": [],
        "weekly_goals": [],
    }
    first = preview(backup)
    assert first["summary"] == {"projects": 0, "next_steps": 0, "weekly_goals": 0}
    assert preview(dict(reversed(list(backup.items()))))["digest"] == first["digest"]
    backup["time_zone"] = "UTC"
    assert preview(backup)["digest"] != first["digest"]
    backup["project_order"] = ["unknown"]
    with pytest.raises(HTTPException):
        preview(backup)


def test_persisted_completion_timestamps_fit_sqlite():
    for model, values in [
        (BackupStep, {"id": "s", "text": "Step"}),
        (BackupGoal, {"id": "g", "text": "Goal", "week_start_on": "2026-11-30"}),
    ]:
        assert model.model_validate({**values, "completed_at": 0}).completed_at == 0
        for invalid in [2**63, -1, True, "10"]:
            with pytest.raises(ValidationError):
                model.model_validate({**values, "completed_at": invalid})
