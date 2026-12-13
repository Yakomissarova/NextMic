import hashlib
import secrets

from sqlalchemy.orm import Session

from app.modules.users.models import User
from app.modules.users.schemas import ProfileCreated


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_profile(db: Session) -> ProfileCreated:
    token = secrets.token_urlsafe(32)
    with db.begin():
        user = User(token_hash=hash_token(token))
        db.add(user)
        db.flush()
        result = ProfileCreated(id=user.id, access_token=token)
    # Ответ отправляется только после успешного commit.
    return result
