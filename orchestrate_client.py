"""
orchestrate_client.py
---------------------
Handles:
  1. IBM Cloud IAM bearer-token exchange (cached until expiry)
  2. Sending user messages to the watsonx Orchestrate agent and returning
     the response text

WXO External API:
  Auth    : Authorization: Bearer <IAM token>
  Chat    : POST {WXO_INSTANCE_URL}/v1/orchestrate/{AGENT_ID}/chat/completions
  Body    : {"stream": false, "messages": [{"role": "user", "content": <text>}]}
  Reply   : choices[0]["message"]["content"]
"""

import time
import os
import httpx
from dotenv import load_dotenv

load_dotenv()

# ---------------------------------------------------------------------------
# Config — fail fast with a human-readable message
# ---------------------------------------------------------------------------
def _require_env(key: str) -> str:
    val = os.environ.get(key, "").strip()
    if not val:
        raise EnvironmentError(
            f"Missing required environment variable: {key}\n"
            f"Copy .env.example to .env and fill in your credentials."
        )
    return val


WXO_INSTANCE_URL: str = _require_env("WXO_INSTANCE_URL").rstrip("/")
IBM_API_KEY:      str = _require_env("IBM_API_KEY")
AGENT_ID:         str = _require_env("AGENT_ID")
IAM_URL: str = os.environ.get(
    "IAM_URL", "https://iam.cloud.ibm.com/identity/token"
).strip()

# ---------------------------------------------------------------------------
# Token cache (module-level, single-process)
# ---------------------------------------------------------------------------
_token_cache: dict = {"access_token": None, "expires_at": 0.0}

REFRESH_BUFFER_SECONDS = 60  # refresh 60 s before actual expiry


def _get_iam_token() -> str:
    """Return a valid IBM Cloud IAM bearer token, refreshing if necessary."""
    now = time.time()
    if _token_cache["access_token"] and now < _token_cache["expires_at"]:
        return _token_cache["access_token"]

    try:
        response = httpx.post(
            IAM_URL,
            data={
                "grant_type": "urn:ibm:params:oauth:grant-type:apikey",
                "apikey": IBM_API_KEY,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=30,
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status == 400:
            raise ValueError(
                "IBM_API_KEY is invalid or malformed. "
                "Check your .env file. (IAM returned 400)"
            ) from exc
        if status == 401:
            raise ValueError(
                "IBM_API_KEY was rejected by IBM IAM (401 Unauthorized). "
                "Verify the key is active in IBM Cloud → Manage → Access → API keys."
            ) from exc
        raise

    payload = response.json()
    access_token: str = payload["access_token"]
    expires_in: int = int(payload.get("expires_in", 3600))

    _token_cache["access_token"] = access_token
    _token_cache["expires_at"] = now + expires_in - REFRESH_BUFFER_SECONDS
    return access_token


# ---------------------------------------------------------------------------
# Main public interface
# ---------------------------------------------------------------------------

def ask_agent(user_message: str) -> str:
    """
    Send *user_message* to the watsonx Orchestrate agent and return
    the agent's plain-text reply.
    """
    token = _get_iam_token()

    url = f"{WXO_INSTANCE_URL}/v1/orchestrate/{AGENT_ID}/chat/completions"
    try:
        response = httpx.post(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            json={
                "stream": False,
                "messages": [{"role": "user", "content": user_message}],
            },
            timeout=60,
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        body = exc.response.text[:400]
        raise ValueError(
            f"WXO agent returned {exc.response.status_code} when sending message.\n"
            f"Response: {body}"
        ) from exc

    data = response.json()
    answer = data["choices"][0]["message"]["content"]
    return answer.strip()
