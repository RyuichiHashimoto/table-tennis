"""大会日程と参照サイトの API のリクエストスキーマ。"""

from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator


def _validate_url(value: str) -> str:
    url = value.strip()
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("url must be an http(s) URL")
    if parsed.username or parsed.password:
        raise ValueError("url must not include credentials")
    return url


def _validate_name(value: str) -> str:
    name = value.strip()
    if not name:
        raise ValueError("name is required")
    return name


class ScheduleVisibilityUpdateRequest(BaseModel):
    hidden: bool


class ScheduleSourceCreateRequest(BaseModel):
    name: str = Field(max_length=200)
    url: str = Field(max_length=2000)
    region: str = Field(default="", max_length=200)
    enabled: bool = True
    memo: str = Field(default="", max_length=2000)

    _name = field_validator("name")(_validate_name)
    _url = field_validator("url")(_validate_url)


class ScheduleSourceUpdateRequest(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    url: str | None = Field(default=None, max_length=2000)
    region: str | None = Field(default=None, max_length=200)
    enabled: bool | None = None
    memo: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        return None if value is None else _validate_name(value)

    @field_validator("url")
    @classmethod
    def _url(cls, value: str | None) -> str | None:
        return None if value is None else _validate_url(value)
