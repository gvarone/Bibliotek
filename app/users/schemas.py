from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from app.users.models import Role

Username = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_]{3,30}$")]
# Los emails se guardan en minúsculas; el índice único sobre lower(email) es la red de seguridad.
NormalizedEmail = Annotated[EmailStr, AfterValidator(lambda email: email.strip().lower())]
Password = Annotated[str, StringConstraints(min_length=8, max_length=128)]


class UserCreate(BaseModel):
    email: NormalizedEmail
    username: Username
    password: Password
    display_name: str | None = Field(default=None, max_length=50)


class UserPublic(BaseModel):
    """Lo que cualquiera puede ver de un usuario (perfil público)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    display_name: str | None
    bio: str | None
    created_at: datetime


class UserPrivate(UserPublic):
    """Lo que ve el propio usuario sobre sí mismo."""

    email: str
    role: Role
    is_verified: bool
