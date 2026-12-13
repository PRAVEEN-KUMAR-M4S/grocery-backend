"""Password hashing (stdlib scrypt, no extra dependency).

Stored format: `scrypt$n$r$p$salt_hex$digest_hex`, so the parameters travel with the
hash and can be raised later without breaking existing accounts.
"""

import hashlib
import hmac
import secrets

ALGORITHM = "scrypt"
N = 2**14
R = 8
P = 1
SALT_BYTES = 16
DK_LEN = 32


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(SALT_BYTES)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=N, r=R, p=P, dklen=DK_LEN
    )
    return f"{ALGORITHM}${N}${R}${P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """Constant-time check of `password` against a stored hash. Never raises."""
    try:
        algorithm, n, r, p, salt_hex, digest_hex = stored.split("$")
        if algorithm != ALGORITHM:
            return False
        expected = bytes.fromhex(digest_hex)
        digest = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(salt_hex),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest, expected)
