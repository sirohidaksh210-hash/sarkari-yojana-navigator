# Sarkari Yojana Navigator

An AI-powered web assistant for Indian government scheme eligibility queries, built with **FastAPI** and **IBM watsonx Orchestrate**.

> Ask about PM Kisan, Ayushman Bharat, PMAY, Sukanya Samriddhi, Atal Pension Yojana, and more — in English or Hindi.

---

## Screenshots

| Live chat with Markdown rendering | Hindi language mode |
|---|---|
| Tables, bold text, lists rendered in-browser | Switch language with one click in the header |

---

## Architecture

```
Browser (static/index.html)
        │  POST /chat  { message }
        ▼
FastAPI (app.py)
        │  ask_agent(message)
        ▼
orchestrate_client.py
   ├─ POST https://iam.cloud.ibm.com/identity/token  → Bearer token
   └─ POST {WXO_INSTANCE_URL}/v1/orchestrate/{AGENT_ID}/chat/completions → reply
```

---

## Project Structure

```
Sarkari Yojna/
├── app.py                  # FastAPI application + demo fallback
├── orchestrate_client.py   # IBM IAM token + watsonx Orchestrate chat client
├── requirements.txt        # Python dependencies
├── test_scenario.py        # Unit & integration tests (36 tests, fully mocked)
├── run.ps1                 # Windows one-click launcher
├── .env.example            # Environment variable template
├── .gitignore
├── README.md
└── static/
    └── index.html          # Responsive chat UI (no external dependencies)
```

---

## Prerequisites

| Tool | Version |
|------|---------|
| Python | 3.10+ |
| pip | latest |
| IBM Cloud account | — |
| watsonx Orchestrate instance | — |

---

## Setup

### 1. Clone the repository

```bash
git clone https://github.com/<your-username>/sarkari-yojana-navigator.git
cd sarkari-yojana-navigator
```

### 2. Create and activate a virtual environment

```bash
python -m venv venv

# Windows
venv\Scripts\activate

# macOS / Linux
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

```bash
# Windows
copy .env.example .env

# macOS / Linux
cp .env.example .env
```

Edit `.env` and fill in your values:

```dotenv
IBM_API_KEY=<your IBM Cloud API key>
WXO_INSTANCE_URL=<your watsonx Orchestrate instance base URL>
AGENT_ID=<your watsonx Orchestrate agent ID>
IAM_URL=https://iam.cloud.ibm.com/identity/token
```

**How to find your values:**

| Variable | Where to find |
|----------|--------------|
| `IBM_API_KEY` | IBM Cloud → **Manage → Access (IAM) → API keys** |
| `WXO_INSTANCE_URL` | watsonx Orchestrate → instance detail page (e.g. `https://dl.watson-orchestrate.ibm.com`) |
| `AGENT_ID` | watsonx Orchestrate → your agent → copy the agent ID (UUID) |
| `IAM_URL` | Fixed — `https://iam.cloud.ibm.com/identity/token` |

---

## Running the Server

### Windows (recommended)

```powershell
.\run.ps1
```

### Any platform

```bash
python app.py
# or directly with uvicorn
uvicorn app:app --reload --host 0.0.0.0 --port 8000
```

Open your browser at **http://localhost:8000**

---

## Features

| Feature | Description |
|---------|-------------|
| 🤖 **Live AI answers** | Powered by IBM watsonx Orchestrate |
| 📋 **Markdown rendering** | Tables, bold, lists, headings rendered natively |
| 🌐 **Hindi / English** | Switch language for questions and suggestions |
| 📋 **Copy replies** | Hover any bot reply → click Copy |
| 🗑 **Clear chat** | Reset the conversation any time |
| ⏱ **Message timestamps** | Each bubble shows send time |
| 🟢 **Status indicator** | Live dot turns amber in demo mode |
| ⬇️ **Scroll-to-bottom** | FAB appears when scrolled up in long chats |
| 🔄 **Demo mode** | Pre-programmed responses when WXO is not configured |
| ✅ **36 unit tests** | Fully mocked, no credentials required |

---

## API Reference

### `POST /chat`

Send a user message and receive the agent's reply.

**Request body**
```json
{ "message": "Am I eligible for PM Kisan Samman Nidhi?" }
```

**Response (200)**
```json
{
  "reply": "To be eligible for PM Kisan Samman Nidhi, you must be a small or marginal farmer...",
  "demo_mode": false
}
```

**Error responses**

| Status | Meaning |
|--------|---------|
| 422 | Validation error (empty / missing message) |
| 502 | Upstream IBM API returned an error |
| 503 | Network connectivity issue reaching IBM services |
| 500 | Unexpected server error |

---

### `GET /health`

Liveness check.

```json
{ "status": "ok", "service": "Sarkari Yojana Navigator", "demo_mode": false }
```

### `GET /status`

Shows configuration state (no secrets exposed).

```json
{
  "IBM_API_KEY": "✅ set",
  "WXO_INSTANCE_URL": "✅ set",
  "IAM_URL": "https://iam.cloud.ibm.com/identity/token",
  "demo_mode": false
}
```

---

## Running Tests

```bash
pip install pytest
pytest test_scenario.py -v
```

The test suite covers:

| Test class | What it tests |
|------------|--------------|
| `TestIAMTokenExchange` | Token fetch, caching, expiry refresh, HTTP errors |
| `TestAskAgent` | Full ask_agent flow, URL structure, request body, no IBM-Instance-ID header, whitespace trimming, error propagation |
| `TestFastAPIEndpoints` | `/health`, `/status`, `/chat` happy path, validation, 502/503 errors, HTML serving |
| `TestDemoFallback` | Keyword-matched demo responses for all 5 schemes |
| `test_scheme_scenario` | 10 parametrised scheme-domain smoke tests (live + demo mode) |

All external HTTP calls are mocked — **no credentials required** to run tests.

---

## Supported Schemes

- **PM Kisan Samman Nidhi** — ₹6,000/year direct benefit for small farmers
- **Ayushman Bharat (PMJAY)** — ₹5 lakh/year health cover for weaker sections
- **Pradhan Mantri Awas Yojana** — affordable housing with interest subsidy
- **Sukanya Samriddhi Yojana** — tax-free savings for girl children
- **Atal Pension Yojana** — guaranteed pension for unorganised sector workers
- **Pradhan Mantri Mudra Yojana** — micro-enterprise loans up to ₹10 lakh
- … and any other scheme your watsonx Orchestrate agent is trained on

---

## Security Notes

- `.env` is in `.gitignore` — credentials are **never** committed.
- The IAM bearer token is cached in memory and auto-refreshed 60 s before expiry.
- Input length is capped at 2,000 characters by the Pydantic model.
- Bot reply HTML is generated from a sanitised Markdown parser (no `innerHTML` on raw API data).

---

## License

MIT
