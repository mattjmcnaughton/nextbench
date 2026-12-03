"""Public profile settings and handle rules (scoping doc P7)."""

import re

from pydantic import Field, field_validator

from nextbench.dtos.content import Input

HANDLE = re.compile(r"[a-z0-9-]{3,30}")
# Names that would read as Nextbench speaking or that echo a route family.
RESERVED_HANDLES = frozenset(
    {
        "about",
        "account",
        "admin",
        "api",
        "app",
        "auth",
        "healthz",
        "help",
        "home",
        "login",
        "logout",
        "mcp",
        "me",
        "new",
        "nextbench",
        "oauth",
        "privacy",
        "profile",
        "projects",
        "public",
        "readyz",
        "root",
        "settings",
        "staff",
        "support",
        "system",
        "terms",
    }
)


def normalize_handle(raw: str) -> str:
    value = raw.strip().lower()
    if not HANDLE.fullmatch(value):
        raise ValueError("Use 3–30 lowercase letters, numbers or dashes")
    if value in RESERVED_HANDLES:
        raise ValueError("That handle is reserved")
    return value


def is_handle(raw: str) -> bool:
    try:
        normalize_handle(raw)
    except ValueError:
        return False
    return True


class ProfileSettings(Input):
    handle: str | None = None
    public_display_name: str | None = Field(default=None, max_length=100)
    profile_public: bool

    @field_validator("handle")
    @classmethod
    def valid_handle(cls, value):
        return None if value is None else normalize_handle(value)

    @field_validator("public_display_name")
    @classmethod
    def display_name(cls, value):
        return (value or "").strip() or None
