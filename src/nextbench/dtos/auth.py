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
