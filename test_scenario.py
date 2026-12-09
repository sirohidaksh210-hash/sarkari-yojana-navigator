"""
test_scenario.py
----------------
Test scenarios for the Sarkari Yojana Navigator backend.

Run:
    pip install pytest pytest-asyncio httpx
    pytest test_scenario.py -v

Environment:
    Tests that call the live IBM services require a valid .env file.
    Pure-unit tests mock external HTTP calls and need no credentials.
"""

import os
import time
import pytest
import httpx
from unittest.mock import patch, MagicMock

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_iam_response(access_token="tok_test", expires_in=3600):
    mock = MagicMock(spec=httpx.Response)
    mock.status_code = 200
    mock.json.return_value = {"access_token": access_token, "expires_in": expires_in}
    mock.raise_for_status.return_value = None
    return mock


def _make_chat_response(reply_text="You are eligible for PM Kisan Yojana."):
    mock = MagicMock(spec=httpx.Response)
    mock.status_code = 200
    mock.json.return_value = {
        "choices": [{"message": {"content": reply_text}}]
    }
    mock.raise_for_status.return_value = None
    return mock


# ---------------------------------------------------------------------------
# 1. IAM token exchange
# ---------------------------------------------------------------------------

class TestIAMTokenExchange:
    def setup_method(self):
        """Reset token cache before each test."""
        import orchestrate_client
        orchestrate_client._token_cache["access_token"] = None
        orchestrate_client._token_cache["expires_at"] = 0.0

    def test_fetches_token_on_first_call(self):
        import orchestrate_client
        with patch("orchestrate_client.httpx.post") as mock_post:
            mock_post.return_value = _make_iam_response("token_xyz")
            token = orchestrate_client._get_iam_token()

        assert token == "token_xyz"
        assert mock_post.call_count == 1
        args, kwargs = mock_post.call_args
        assert "grant_type" in kwargs["data"]
        assert kwargs["data"]["grant_type"] == "urn:ibm:params:oauth:grant-type:apikey"

    def test_uses_cached_token_before_expiry(self):
        import orchestrate_client
        with patch("orchestrate_client.httpx.post") as mock_post:
            mock_post.return_value = _make_iam_response("cached_token")
            orchestrate_client._get_iam_token()  # prime cache
            token = orchestrate_client._get_iam_token()  # should use cache

        assert token == "cached_token"
        assert mock_post.call_count == 1  # only one network call

    def test_refreshes_token_after_expiry(self):
        import orchestrate_client
        with patch("orchestrate_client.httpx.post") as mock_post:
            mock_post.return_value = _make_iam_response("old_token", expires_in=1)
            orchestrate_client._get_iam_token()

            # Manually expire the token
            orchestrate_client._token_cache["expires_at"] = time.time() - 1

            mock_post.return_value = _make_iam_response("new_token")
            token = orchestrate_client._get_iam_token()

        assert token == "new_token"
        assert mock_post.call_count == 2

    def test_raises_on_iam_http_error(self):
        import orchestrate_client
        with patch("orchestrate_client.httpx.post") as mock_post:
            mock_response = MagicMock(spec=httpx.Response)
            mock_response.status_code = 401
            mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
                "Unauthorized", request=MagicMock(), response=mock_response
            )
            mock_post.return_value = mock_response

            with pytest.raises((httpx.HTTPStatusError, ValueError)):
                orchestrate_client._get_iam_token()

    def test_raises_valueerror_on_401(self):
        """IAM 401 is converted to a human-readable ValueError."""
        import orchestrate_client
        with patch("orchestrate_client.httpx.post") as mock_post:
            mock_response = MagicMock(spec=httpx.Response)
            mock_response.status_code = 401
            mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
                "Unauthorized", request=MagicMock(), response=mock_response
            )
            mock_post.return_value = mock_response

            with pytest.raises(ValueError, match="401"):
                orchestrate_client._get_iam_token()


# ---------------------------------------------------------------------------
# 2. ask_agent end-to-end (mocked)
# ---------------------------------------------------------------------------

class TestAskAgent:
    def setup_method(self):
        import orchestrate_client
        orchestrate_client._token_cache["access_token"] = None
        orchestrate_client._token_cache["expires_at"] = 0.0

    def _patch_all(self, reply="PM Kisan requires land ownership."):
        """Return a context manager that patches IAM + chat calls."""
        return patch("orchestrate_client.httpx.post", side_effect=[
            _make_iam_response(),
            _make_chat_response(reply),
        ])

    def test_returns_agent_reply(self):
        import orchestrate_client
        with self._patch_all("You are eligible for Ayushman Bharat.") as mock_post:
            answer = orchestrate_client.ask_agent("Am I eligible for Ayushman Bharat?")

        assert "eligible" in answer.lower()
        assert mock_post.call_count == 2  # IAM + chat

    def test_strips_whitespace_from_reply(self):
        import orchestrate_client
        with patch("orchestrate_client.httpx.post", side_effect=[
            _make_iam_response(),
            _make_chat_response("   trimmed reply   "),
        ]):
            answer = orchestrate_client.ask_agent("test")
        assert answer == "trimmed reply"

    def test_propagates_error_on_chat_failure(self):
        import orchestrate_client
        mock_response = MagicMock(spec=httpx.Response)
        mock_response.status_code = 502
        mock_response.text = "bad gateway"
        with patch("orchestrate_client.httpx.post", side_effect=[
            _make_iam_response(),
            httpx.HTTPStatusError(
                "Bad Gateway",
                request=MagicMock(),
                response=mock_response,
            ),
        ]):
            with pytest.raises((httpx.HTTPStatusError, ValueError)):
                orchestrate_client.ask_agent("some query")

    def test_chat_url_contains_agent_id(self):
        """POST URL must include AGENT_ID and the new path."""
        import orchestrate_client
        with patch("orchestrate_client.httpx.post", side_effect=[
            _make_iam_response(),
            _make_chat_response("ok"),
        ]) as mock_post:
            orchestrate_client.ask_agent("test")

        # second call is the chat completion call
        chat_call_url = mock_post.call_args_list[1][0][0]
        assert orchestrate_client.AGENT_ID in chat_call_url
        assert "/v1/orchestrate/" in chat_call_url
        assert "/chat/completions" in chat_call_url

    def test_chat_request_body(self):
        """Request body must have stream=False and messages list."""
        import orchestrate_client
        with patch("orchestrate_client.httpx.post", side_effect=[
            _make_iam_response(),
            _make_chat_response("ok"),
        ]) as mock_post:
            orchestrate_client.ask_agent("hello world")

        _, kwargs = mock_post.call_args_list[1]
        body = kwargs["json"]
        assert body["stream"] is False
        assert body["messages"] == [{"role": "user", "content": "hello world"}]

    def test_no_instance_id_header(self):
        """IBM-Instance-ID header must NOT be present in the chat request."""
        import orchestrate_client
        with patch("orchestrate_client.httpx.post", side_effect=[
            _make_iam_response(),
            _make_chat_response("ok"),
        ]) as mock_post:
            orchestrate_client.ask_agent("test")

        _, kwargs = mock_post.call_args_list[1]
        assert "IBM-Instance-ID" not in kwargs["headers"]


# ---------------------------------------------------------------------------
# 3. FastAPI endpoint tests
# ---------------------------------------------------------------------------

@pytest.fixture
def test_client():
    # Ensure demo mode is OFF for live-WXO endpoint tests
    import app as app_module
    original_demo = app_module._demo_mode
    original_fn   = app_module._ask_agent_fn
    yield
    app_module._demo_mode    = original_demo
    app_module._ask_agent_fn = original_fn


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from app import app
    return TestClient(app)


class TestFastAPIEndpoints:
    def test_health_returns_ok(self, client):
        res = client.get("/health")
        assert res.status_code == 200
        assert res.json()["status"] == "ok"

    def test_status_endpoint_exists(self, client):
        res = client.get("/status")
        assert res.status_code == 200
        data = res.json()
        assert "IBM_API_KEY" in data
        assert "WXO_INSTANCE_URL" in data
        assert "demo_mode" in data

    def test_chat_returns_reply_in_live_mode(self, client, test_client):
        import app as app_module
        app_module._demo_mode = False
        app_module._ask_agent_fn = lambda msg: "You qualify for PM Kisan."
        res = client.post("/chat", json={"message": "Am I eligible for PM Kisan?"})
        assert res.status_code == 200
        data = res.json()
        assert "qualify" in data["reply"].lower()
        assert data["demo_mode"] is False

    def test_chat_returns_demo_reply_in_demo_mode(self, client, test_client):
        import app as app_module
        app_module._demo_mode = True
        app_module._ask_agent_fn = None
        res = client.post("/chat", json={"message": "Tell me about PM Kisan"})
        assert res.status_code == 200
        data = res.json()
        assert data["demo_mode"] is True
        assert len(data["reply"]) > 0

    def test_chat_rejects_empty_message(self, client):
        res = client.post("/chat", json={"message": ""})
        assert res.status_code == 422  # Pydantic validation error

    def test_chat_rejects_missing_message_field(self, client):
        res = client.post("/chat", json={})
        assert res.status_code == 422

    def test_chat_handles_upstream_http_error(self, client, test_client):
        import app as app_module
        mock_resp = MagicMock(spec=httpx.Response)
        mock_resp.status_code = 502
        mock_resp.text = "bad gateway"
        err = httpx.HTTPStatusError("Bad Gateway", request=MagicMock(), response=mock_resp)
        app_module._demo_mode = False
        app_module._ask_agent_fn = MagicMock(side_effect=err)
        res = client.post("/chat", json={"message": "test query"})
        assert res.status_code == 502

    def test_chat_handles_network_error(self, client, test_client):
        import app as app_module
        app_module._demo_mode = False
        app_module._ask_agent_fn = MagicMock(side_effect=httpx.RequestError("timeout"))
        res = client.post("/chat", json={"message": "test query"})
        assert res.status_code == 503

    def test_root_serves_html(self, client):
        res = client.get("/")
        assert res.status_code == 200
        assert "text/html" in res.headers["content-type"]


# ---------------------------------------------------------------------------
# 4. Demo fallback responses
# ---------------------------------------------------------------------------

class TestDemoFallback:
    def test_pm_kisan_keyword(self):
        from app import _demo_ask
        reply = _demo_ask("Am I eligible for PM Kisan Samman Nidhi?")
        assert "PM Kisan" in reply
        assert "DEMO" in reply

    def test_ayushman_keyword(self):
        from app import _demo_ask
        reply = _demo_ask("Tell me about Ayushman Bharat")
        assert "Ayushman" in reply

    def test_awas_keyword(self):
        from app import _demo_ask
        reply = _demo_ask("How to apply for Pradhan Mantri Awas Yojana?")
        assert "PMAY" in reply or "Awas" in reply

    def test_sukanya_keyword(self):
        from app import _demo_ask
        reply = _demo_ask("Tell me about Sukanya Samriddhi Yojana")
        assert "Sukanya" in reply

    def test_atal_pension_keyword(self):
        from app import _demo_ask
        reply = _demo_ask("What is Atal Pension Yojana?")
        assert "Atal Pension" in reply

    def test_unknown_query_returns_default(self):
        from app import _demo_ask
        reply = _demo_ask("what schemes are there for fishermen?")
        assert "DEMO MODE" in reply


# ---------------------------------------------------------------------------
# 5. Scheme-domain scenario tests (integration smoke, mocked)
# ---------------------------------------------------------------------------

SCHEME_SCENARIOS = [
    (
        "I am a farmer with 2 acres of land. Am I eligible for PM Kisan Samman Nidhi?",
        "PM Kisan",
    ),
    (
        "My family income is below 5 lakh per year. Can I get Ayushman Bharat health cover?",
        "Ayushman",
    ),
    (
        "I want to build a house. How do I apply for Pradhan Mantri Awas Yojana?",
        "Awas",
    ),
    (
        "I have a daughter aged 3. Tell me about Sukanya Samriddhi Yojana.",
        "Sukanya",
    ),
    (
        "What are the benefits of Atal Pension Yojana for unorganised sector workers?",
        "Atal Pension",
    ),
]


@pytest.mark.parametrize("query, keyword", SCHEME_SCENARIOS)
def test_scheme_scenario_live_mode(query, keyword, client, test_client):
    """Each scheme query in live mode should return a 200 with a non-empty reply."""
    import app as app_module
    mock_reply = f"Here is information about {keyword} scheme eligibility."
    app_module._demo_mode = False
    app_module._ask_agent_fn = lambda msg: mock_reply
    res = client.post("/chat", json={"message": query})
    assert res.status_code == 200
    data = res.json()
    assert "reply" in data
    assert len(data["reply"]) > 0
    assert keyword in data["reply"]


@pytest.mark.parametrize("query, keyword", SCHEME_SCENARIOS)
def test_scheme_scenario_demo_mode(query, keyword, client, test_client):
    """Each scheme query in demo mode should return a 200 with a non-empty reply."""
    import app as app_module
    app_module._demo_mode = True
    app_module._ask_agent_fn = None
    res = client.post("/chat", json={"message": query})
    assert res.status_code == 200
    data = res.json()
    assert "reply" in data
    assert len(data["reply"]) > 0
    assert data["demo_mode"] is True
