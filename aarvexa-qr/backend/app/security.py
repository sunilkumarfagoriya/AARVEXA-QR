import os, hmac, hashlib, base64, json, secrets, time
try:
    from argon2 import PasswordHasher
    from argon2.exceptions import VerifyMismatchError
    _ph = PasswordHasher()
    def hash_password(pw: str) -> str:
        return _ph.hash(pw)
    def verify_password(pw: str, hashed: str) -> bool:
        try:
            return _ph.verify(hashed, pw)
        except Exception:
            return False
except Exception:  # fallback: PBKDF2-HMAC-SHA256, 600k iterations
    def hash_password(pw: str) -> str:
        salt = secrets.token_bytes(16)
        dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 600_000)
        return f"pbkdf2${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"
    def verify_password(pw: str, hashed: str) -> bool:
        try:
            _, salt_b64, dk_b64 = hashed.split("$")
            dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), base64.b64decode(salt_b64), 600_000)
            return hmac.compare_digest(base64.b64encode(dk).decode(), dk_b64)
        except Exception:
            return False

SECRET = os.getenv("JWT_SECRET", "dev-only-change-me-in-production-please-32chars")
TOKEN_TTL = int(os.getenv("SESSION_TTL_SECONDS", "28800"))  # 8h

def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()
def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))

def create_token(user, jti: str) -> str:
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = _b64(json.dumps({
        "sub": user.id, "email": user.email, "role": user.role,
        "restaurant_id": user.restaurant_id, "jti": jti,
        "exp": int(time.time()) + TOKEN_TTL, "iat": int(time.time()),
    }).encode())
    sig = _b64(hmac.new(SECRET.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest())
    return f"{header}.{payload}.{sig}"

def decode_token(token: str):
    try:
        header, payload, sig = token.split(".")
        expected = _b64(hmac.new(SECRET.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            return None
        data = json.loads(_unb64(payload))
        if data.get("exp", 0) < int(time.time()):
            return None
        return data
    except Exception:
        return None

def new_qr_token() -> str:
    return secrets.token_urlsafe(32)  # 256-bit, non-guessable
