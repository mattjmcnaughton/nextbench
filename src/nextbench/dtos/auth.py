"""Browser credential-management inputs, never database records."""

from pydantic import BaseModel, ConfigDict, Field, field_validator


class KeyName(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=120)


class KeyCreate(KeyName):
    scope: str = Field(max_length=256)
    expires_in_days: int | None = Field(default=None, ge=1, le=3650, strict=True)

    @field_validator("scope")
    @classmethod
    def valid_scope(cls, value):
        from nextbench.security import canonical_scope

        return canonical_scope(value)


class ClientRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    client_name: str = Field(default="MCP client", min_length=1, max_length=80)
    redirect_uris: list[str] = Field(min_length=1, max_length=10)
    token_endpoint_auth_method: str = "none"
    grant_types: list[str] = ["authorization_code", "refresh_token"]
    response_types: list[str] = ["code"]


class AccessRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    email: str = Field(max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    # Hidden from people; a bot that fills it in is answered but not stored.
    website: str = Field(default="", max_length=200)

    @field_validator("email")
    @classmethod
    def lowercase(cls, value):
        # Some characters grow when lowercased; the stored column holds 320.
        value = value.lower()
        if len(value) > 320:
            raise ValueError("Email too long")
        return value
