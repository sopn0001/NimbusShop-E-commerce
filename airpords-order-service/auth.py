import os
import logging
from functools import lru_cache

import httpx
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

logger = logging.getLogger(__name__)

TENANT_ID = os.getenv("AZURE_TENANT_ID", "")
CLIENT_ID = os.getenv("AZURE_CLIENT_ID", "")

JWKS_URL   = f"https://login.microsoftonline.com/{TENANT_ID}/discovery/v2.0/keys"
ISSUER_V2  = f"https://login.microsoftonline.com/{TENANT_ID}/v2.0"

bearer_scheme = HTTPBearer(auto_error=False)


@lru_cache(maxsize=1)
def _get_jwks() -> dict:
    """Fetch Microsoft's public signing keys (cached in memory)."""
    response = httpx.get(JWKS_URL, timeout=10)
    response.raise_for_status()
    return response.json()


def _validate_token(token: str) -> dict:
    """Validate the JWT against Microsoft Entra ID's public keys."""
    try:
        jwks = _get_jwks()
        payload = jwt.decode(
            token,
            jwks,
            algorithms=["RS256"],
            audience=CLIENT_ID,
            issuer=ISSUER_V2,
            options={"verify_at_hash": False},
        )
        return payload
    except JWTError as exc:
        logger.warning("Token validation failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
            headers={"WWW-Authenticate": "Bearer"},
        )


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
) -> dict:
    """
    FastAPI dependency — validates the Bearer token and returns the claims.
    Raises 401 if the token is missing or invalid.
    """
    if not TENANT_ID or not CLIENT_ID:
        # Auth not configured (local dev without Entra) — skip validation
        logger.warning("AZURE_TENANT_ID / AZURE_CLIENT_ID not set — auth is disabled")
        return {"name": "dev-user", "email": "dev@localhost"}

    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return _validate_token(credentials.credentials)
