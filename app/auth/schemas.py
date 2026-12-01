from typing import Literal

from pydantic import BaseModel, Field

from app.users.schemas import NormalizedEmail, Password


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105  (no es una contraseña)
    expires_in: int  # segundos


class MessageResponse(BaseModel):
    detail: str


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=1, max_length=200)


class ResendVerificationRequest(BaseModel):
    email: NormalizedEmail


class ForgotPasswordRequest(BaseModel):
    email: NormalizedEmail


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=1, max_length=200)
    password: Password
