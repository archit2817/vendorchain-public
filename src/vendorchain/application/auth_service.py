from __future__ import annotations

from datetime import datetime, timedelta, timezone

from vendorchain.application.errors import AuthError, ConflictError, ValidationError
from vendorchain.application.ports import (
    PasswordHasher,
    SessionRepo,
    UnitOfWork,
    UserRepo,
)
from vendorchain.domain.entities import Session, User, utcnow
from vendorchain.infrastructure.crypto import new_token


class AuthService:
    def __init__(
        self,
        users: UserRepo,
        sessions: SessionRepo,
        hasher: PasswordHasher,
        uow: UnitOfWork,
        session_hours: int = 12,
    ) -> None:
        self.users = users
        self.sessions = sessions
        self.hasher = hasher
        self.uow = uow
        self.session_hours = session_hours

    def register(self, email: str, password: str) -> User:
        email = email.strip().lower()
        if "@" not in email or len(email) > 320:
            raise ValidationError("invalid email")
        if len(password) < 10:
            raise ValidationError("password must be at least 10 characters")
        if self.users.get_by_email(email):
            raise ConflictError("email already registered")
        user = User(email=email, password_hash=self.hasher.hash(password))
        self.users.add(user)
        self.uow.commit()
        return user

    def login(self, email: str, password: str) -> Session:
        user = self.users.get_by_email(email.strip().lower())
        if not user or not self.hasher.verify(password, user.password_hash):
            raise AuthError("invalid credentials")
        self.sessions.delete_expired(utcnow())
        session = Session(
            user_id=user.id,
            token=new_token(),
            expires_at=utcnow() + timedelta(hours=self.session_hours),
        )
        self.sessions.add(session)
        self.uow.commit()
        return session

    def logout(self, token: str) -> None:
        self.sessions.delete(token)
        self.uow.commit()

    def resolve_user(self, token: str | None) -> User | None:
        if not token:
            return None
        session = self.sessions.get_by_token(token)
        if not session:
            return None
        now = utcnow()
        exp = session.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp < now:
            self.sessions.delete(token)
            self.uow.commit()
            return None
        return self.users.get_by_id(session.user_id)
