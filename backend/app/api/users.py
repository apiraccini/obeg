from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, StringConstraints

from app.api.deps import UsersDep
from app.domain.user import User
from app.storage.users import UserExistsError

router = APIRouter(prefix='/api/users', tags=['users'])


class NewUser(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


@router.get('')
def list_users(users: UsersDep) -> list[User]:
    return users.all()


@router.post('', status_code=status.HTTP_201_CREATED)
def create_user(new: NewUser, users: UsersDep) -> User:
    try:
        return users.create(new.name)
    except UserExistsError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f'A User named "{new.name}" already exists.'
        ) from None
