"""Explicit local-only synthetic fixture, never normal-account onboarding."""

import asyncio
from datetime import date, timedelta

from sqlalchemy import select

from nextbench.config import Settings
from nextbench.db import make_engine
from nextbench.models.auth import browser_sessions
from nextbench.models.portfolio import STAGES, portfolios, users
from nextbench.security import CONTENT_SCOPES, Actor, digest
from nextbench.services.browser_auth import admit_identity
from nextbench.services.content import execute, now, preview, read

CATALOG = [
    (
        "Meridian",
        "A quiet dashboard for household energy.",
        "Make the daily view useful before adding another chart.",
        "Compare one winter week with last year; keep weather context visible.",
    ),
    (
        "Fieldnotes",
        "A small, dependable home for trail observations.",
        "Protect the simple capture flow. Reliability is the feature.",
        "Offline sync passed a synthetic exercise. Revisit conflict copy next session.",
    ),
    (
        "Canopy",
        "Plan garden beds around seasons, not spreadsheets.",
        "Finish the planting calendar and invite a tiny test group.",
        "The first plan should fit on a phone. Defer sensors until the flow works.",
    ),
    (
        "Tandem",
        "An experiment in calmer pair-programming sessions.",
        "Test whether a shared session checklist actually helps.",
        "Keep this a prototype. Three interviews beat a scheduling feature.",
    ),
    (
        "Waypoint",
        "Turn a weekend idea into a walkable route.",
        "Ship one excellent saved-route workflow next.",
        "Candidate for a focused build. Avoid booking, feeds and live location.",
    ),
    (
        "Paperkite",
        "A possible home inventory built around repair.",
        "Understand the maintenance habit before building a catalog.",
        "Question: would a seasonal checklist work better than a searchable database?",
    ),
    (
        "Benchkit",
        "Reusable scripts for repeatable local development.",
        "Reduce the number of steps between clone and a useful test.",
        "Internal only. Keep setup deterministic and document the escape hatch.",
    ),
    (
        "Lantern",
        "A reading queue with room for personal context.",
        "Tighten keyboard capture and the weekly review.",
        "Synthetic feedback: the reason for saving a link matters more than tags.",
    ),
    (
        "Harbor",
        "Lightweight check-ins for a neighborhood workshop.",
        "Keep the roster fast and the export boring.",
        "A deliberately small scope: attendance and notes, not membership billing.",
    ),
    (
        "Juniper",
        "A focused recipe notebook for repeat cooking.",
        "Polish ingredient scaling before the preview release.",
        "Test asymmetric quantities and fractions; never round stored measurements.",
    ),
    (
        "Smallhours",
        "An ambient timer for creative practice.",
        "Explore a single-session flow with no streak pressure.",
        "An incubator experiment, not a promise of a launch date.",
    ),
    (
        "Northstar",
        "A personal map of recurring research questions.",
        "Draft the smallest question-to-evidence workflow.",
        "After Waypoint. Start with links and notes, not document ingestion.",
    ),
    (
        "Threadleaf",
        "A sketch for sharing small neighborhood resources.",
        "Clarify who maintains a listing before writing code.",
        "Considering only. No commitments or verified deployments implied.",
    ),
    (
        "Tracebox",
        "Tiny fixtures for testing failure and recovery.",
        "Make rollback and restore checks easy to repeat.",
        "Tooling for local synthetic data. It must never touch a production database.",
    ),
]

# Two open steps and one finished step for each catalog project.
STEPS = {
    "Meridian": (
        "Add weather context to the daily view",
        "Compare one winter week with last year",
        "Sketch the daily summary card",
    ),
    "Fieldnotes": (
        "Rewrite the sync-conflict message",
        "Test capture with airplane mode on",
        "Run the offline sync exercise",
    ),
    "Canopy": (
        "Finish the planting calendar",
        "Invite three gardeners to try it",
        "Fit the bed plan on a phone screen",
    ),
    "Tandem": (
        "Run three pairing-session interviews",
        "Draft the shared session checklist",
        "Write down what the prototype will not do",
    ),
    "Waypoint": (
        "Ship the saved-route workflow",
        "Print a route to one page",
        "Cut booking and live location from scope",
    ),
    "Paperkite": (
        "Interview two people about home repairs",
        "Compare a seasonal checklist with search",
        "List the first ten repair records",
    ),
    "Benchkit": (
        "Make the first test run after clone",
        "Document the escape hatch",
        "Pin the setup toolchain",
    ),
    "Lantern": (
        "Tighten keyboard capture",
        "Prompt for a reason when saving a link",
        "Draft the weekly review screen",
    ),
    "Harbor": (
        "Export the roster as CSV",
        "Speed up the check-in search",
        "Confirm attendance and notes are the whole scope",
    ),
    "Juniper": (
        "Polish ingredient scaling",
        "Test fractions and asymmetric quantities",
        "Import five favorite recipes",
    ),
    "Smallhours": (
        "Prototype a single-session timer",
        "Pick three ambient sounds",
        "Remove streaks from the design",
    ),
    "Northstar": (
        "Draft the question-to-evidence flow",
        "Collect ten recurring questions",
        "Decide to start with links and notes",
    ),
    "Threadleaf": (
        "Decide who maintains a listing",
        "Talk to the community board",
        "Write the one-paragraph pitch",
    ),
    "Tracebox": (
        "Make the restore check one command",
        "Add a failing-migration fixture",
        "Guard against production databases",
    ),
}


async def seed(settings):
    if not settings.demo_mode or settings.environment not in {"local", "test"}:
        raise ValueError("Synthetic fixture requires explicit local/test demo mode")
    engine = make_engine(settings.database_url)
    try:
        raw = await admit_identity(engine, settings, {}, demo=True)
        async with engine.connect() as connection:
            user = (
                (
                    await connection.execute(
                        select(users).where(users.c.issuer == "nextbench:demo")
                    )
                )
                .mappings()
                .one()
            )
            portfolio = (
                (
                    await connection.execute(
                        select(portfolios).where(
                            portfolios.c.owner_user_id == user["id"]
                        )
                    )
                )
                .mappings()
                .one()
            )
            session = (
                await connection.execute(
                    select(browser_sessions.c.id).where(
                        browser_sessions.c.token_digest == digest(raw)
                    )
                )
            ).scalar_one()
        actor = Actor(user["id"], portfolio["id"], "browser", session, CONTENT_SCOPES)
        state = await read(engine, actor)
        if state["projects"] or state["weekly_goals"]:
            print("Synthetic portfolio already contains content; left unchanged.")
            return
        week = date.fromisoformat(state["current_week"])
        projects = []
        for index, (name, summary, direction, notes) in enumerate(CATALOG):
            first, second, done = STEPS[name]
            projects.append(
                {
                    "id": f"demo-{index}",
                    "name": name,
                    "stage": STAGES[index % len(STAGES)],
                    "summary": summary,
                    "direction": direction,
                    "notes": notes,
                    "repository_url": f"https://example.com/synthetic/{name.lower()}",
                    "next_steps": [
                        {
                            "id": f"step-{index}-0",
                            "text": first,
                            "due_on": (week + timedelta(days=3)).isoformat(),
                            "completed_at": None,
                        },
                        {
                            "id": f"step-{index}-1",
                            "text": second,
                            "due_on": None,
                            "completed_at": None,
                        },
                        {
                            "id": f"step-{index}-2",
                            "text": done,
                            "due_on": None,
                            "completed_at": now() - 86_400_000,
                        },
                    ],
                }
            )
        goals = [
            ("Finish the energy comparison with weather context", "demo-0", False),
            ("Try Canopy's planting calendar on a small screen", "demo-2", False),
            ("Protect one afternoon for a portfolio review", None, False),
            ("Write down what we are intentionally not building", None, True),
        ]
        backup = {
            "format": "nextbench-portfolio-v1",
            "exported_at": now(),
            "time_zone": "America/New_York",
            "projects": projects,
            "project_order": [p["id"] for p in projects],
            "weekly_goals": [
                {
                    "id": f"goal-{index}",
                    "text": text,
                    "project_id": project_id,
                    "week_start_on": week.isoformat(),
                    "completed_at": now() if complete else None,
                }
                for index, (text, project_id, complete) in enumerate(goals)
            ]
            + [
                {
                    "id": "previous-goal",
                    "text": "Sketch the first three garden-bed plans",
                    "project_id": "demo-2",
                    "week_start_on": (week - timedelta(days=7)).isoformat(),
                    "completed_at": None,
                }
            ],
        }
        await execute(
            engine,
            actor,
            "import_replace",
            {"backup": backup, "digest": preview(backup)["digest"], "confirm": True},
            state["portfolio"]["revision"],
        )
        print(
            "Created 14 synthetic projects, 42 next steps and 5 weekly goals. "
            "No owner project facts used."
        )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed(Settings()))
