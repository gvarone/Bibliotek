from fastapi import APIRouter, HTTPException, status

from app.auth.dependencies import CurrentUser, DbSession
from app.users import service
from app.users.schemas import UserPrivate, UserPublic

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me")
def read_me(user: CurrentUser) -> UserPrivate:
    return UserPrivate.model_validate(user)


@router.get("/{username}")
def read_profile(username: str, db: DbSession) -> UserPublic:
    user = service.get_by_username(db, username)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuario no encontrado")
    return UserPublic.model_validate(user)
