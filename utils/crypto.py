"""Encrypts saved login passwords at rest (Fernet / AES).

Key: CREDENTIALS_KEY from .env (generate with
    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
If it's not set, a key is derived from JWT_SECRET. Either way: once passwords are saved,
do NOT change that value, or the saved passwords can no longer be read.
"""
import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from utils.config import settings


def _fernet() -> Fernet:
    key = settings.CREDENTIALS_KEY
    if not key:
        key = base64.urlsafe_b64encode(hashlib.sha256(("creds:" + settings.JWT_SECRET).encode()).digest()).decode()
    return Fernet(key.encode())


def encrypt(plain: str) -> str:
    return _fernet().encrypt(plain.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        raise ValueError("Cannot decrypt: CREDENTIALS_KEY / JWT_SECRET changed since this password was saved")