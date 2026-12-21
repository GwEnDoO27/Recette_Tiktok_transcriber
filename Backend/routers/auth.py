import secrets
from typing import Optional

from fastapi import Header, HTTPException, Request


def require_api_key(request: Request, x_api_key: Optional[str] = Header(None)) -> None:
    expected = request.app.state.api_key
    if not secrets.compare_digest((x_api_key or "").encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Clé API absente ou incorrecte.")
