from pydantic import BaseModel, Field


class RegisterIn(BaseModel):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=6, max_length=64)


class LoginIn(BaseModel):
    username: str
    password: str


class InitUploadIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    size: int = Field(gt=0)
    md5: str = Field(min_length=32, max_length=32)


class ShareIn(BaseModel):
    ttl_hours: int | None = Field(default=None, ge=1, le=24 * 7)