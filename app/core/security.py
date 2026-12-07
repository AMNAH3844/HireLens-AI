"""Password hashing with the standard library only (scrypt, PBKDF2 fallback)."""
import hashlib
import hmac
import os


def _derive(password: str, salt: bytes, scheme: str) -> bytes:
    if scheme == "scrypt":
        return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000, dklen=32)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    scheme = "scrypt" if hasattr(hashlib, "scrypt") else "pbkdf2"
    try:
        dk = _derive(password, salt, scheme)
    except (ValueError, MemoryError):  # some OpenSSL builds lack scrypt
        scheme = "pbkdf2"
        dk = _derive(password, salt, scheme)
    return f"{scheme}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        scheme, salt_hex, dk_hex = stored.split("$")
        dk = _derive(password, bytes.fromhex(salt_hex), scheme)
    except (ValueError, MemoryError):
        return False
    return hmac.compare_digest(dk.hex(), dk_hex)
