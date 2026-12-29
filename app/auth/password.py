from threading import BoundedSemaphore
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher
from argon2 import Type


# Bound memory consumed by simultaneous Argon2 jobs on small instances.
_slots = BoundedSemaphore(2)
password_hash = PasswordHash((Argon2Hasher(type=Type.ID),))


def hash_password(password: str) -> str:
    with _slots:
        return password_hash.hash(password)


def verify_password(
    plain_password: str,
    hashed_password: str,
) -> bool:
    with _slots:
        return password_hash.verify(plain_password, hashed_password)
