import base64
import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .config import settings
from .database import get_db
from .models import AuditLog, RevokedToken

_fernet = Fernet(settings.fernet_key.encode("ascii"))
_bearer = HTTPBearer(auto_error=False)


def hash_secret(plain_secret: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        plain_secret.encode("utf-8"),
        salt.encode("ascii"),
        100_000,
    )
    return f"pbkdf2_sha256${salt}${dk.hex()}"


def verify_secret(plain_secret: str, stored_hash: str) -> bool:
    try:
        scheme, salt, expected_hex = stored_hash.split("$", 2)
        if scheme != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            plain_secret.encode("utf-8"),
            salt.encode("ascii"),
            100_000,
        )
        return hmac.compare_digest(dk.hex(), expected_hex)
    except Exception:
        return False


def encrypt_content(plaintext: str) -> str:
    token = _fernet.encrypt(plaintext.encode("utf-8"))
    return token.decode("ascii")


def decrypt_content(ciphertext: str) -> str:
    try:
        return _fernet.decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except InvalidToken:
        return "[decryption error]"


def compute_hmac(message_id: str, sender_id: str, content: str, timestamp_iso: str) -> str:
    payload = f"{message_id}|{sender_id}|{content}|{timestamp_iso}".encode("utf-8")
    key = settings.hmac_key.encode("utf-8")
    return hmac.new(key, payload, hashlib.sha256).hexdigest()


def verify_hmac(message_id: str, sender_id: str, content: str, timestamp_iso: str, tag: str) -> bool:
    expected = compute_hmac(message_id, sender_id, content, timestamp_iso)
    return hmac.compare_digest(expected, tag)


def create_access_token(user_id: str, role: str, ttl_minutes: Optional[int] = None) -> tuple[str, str, datetime]:
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=ttl_minutes or settings.token_ttl_minutes)
    jti = str(uuid.uuid4())
    payload = {
        "sub": user_id,
        "role": role,
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm="HS256")
    return token, jti, expires_at


def decode_access_token(token: str, db: Session) -> dict:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired") from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token") from exc

    jti = payload.get("jti")
    if jti and db.get(RevokedToken, jti) is not None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token revoked")
    return payload


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    db: Session = Depends(get_db),
) -> dict:
    if credentials is None or not credentials.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token")
    return decode_access_token(credentials.credentials, db)


def log_audit(
    db: Session,
    actor_id: str,
    actor_role: str,
    action: str,
    target_type: str,
    target_id: str,
    detail: str = "",
) -> None:
    db.add(
        AuditLog(
            actor_id=actor_id,
            actor_role=actor_role,
            action=action,
            target_type=target_type,
            target_id=target_id,
            detail=detail,
        )
    )
    db.commit()
