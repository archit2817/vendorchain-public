from __future__ import annotations

import secrets

from argon2 import PasswordHasher as Argon2Hasher
from argon2.exceptions import VerifyMismatchError


class Argon2PasswordHasher:
    def __init__(self) -> None:
        self._ph = Argon2Hasher(time_cost=3, memory_cost=65536, parallelism=2)

    def hash(self, password: str) -> str:
        return self._ph.hash(password)

    def verify(self, password: str, password_hash: str) -> bool:
        try:
            return self._ph.verify(password_hash, password)
        except VerifyMismatchError:
            return False


def new_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)
