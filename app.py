"""
app.py
------
FastAPI backend for the Sarkari Yojana Navigator.

Endpoints
---------
GET  /            → serves static/index.html
POST /chat        → receives user query, calls watsonx Orchestrate, returns answer
GET  /health      → liveness check
GET  /status      → shows config status (env vars set, WXO reachable)
"""

import os
import sys
import logging
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
import httpx
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Startup environment validation
# ---------------------------------------------------------------------------
_startup_warnings: list[str] = []
_demo_mode: bool = False

def _check_env() -> None:
    global _demo_mode
    missing = []
    for key in ("IBM_API_KEY", "WXO_INSTANCE_URL"):
        val = os.environ.get(key, "").strip()
        if not val or val.startswith("your_"):
            missing.append(key)

    if missing:
        _demo_mode = True
        msg = (
            f"⚠️  DEMO MODE ACTIVE — missing/placeholder env vars: {', '.join(missing)}\n"
            f"   Copy .env.example → .env and fill in real credentials to connect to IBM WXO."
        )
        logger.warning(msg)
        _startup_warnings.append(msg)
    else:
        logger.info("✅ Environment variables loaded: IBM_API_KEY, WXO_INSTANCE_URL, IAM_URL")

_check_env()

# Only import orchestrate_client if we have real credentials
if not _demo_mode:
    try:
        from orchestrate_client import ask_agent as _real_ask_agent
        _ask_agent_fn = _real_ask_agent
        logger.info("✅ orchestrate_client loaded successfully")
    except EnvironmentError as exc:
        _demo_mode = True
        logger.warning(f"⚠️  Could not load orchestrate_client: {exc}")
        _ask_agent_fn = None
else:
    _ask_agent_fn = None


# ---------------------------------------------------------------------------
# Demo fallback responses (used when WXO is not configured)
# ---------------------------------------------------------------------------
_DEMO_RESPONSES: dict[str, str] = {
    "pm kisan": (
        "PM Kisan Samman Nidhi — Eligibility:\n"
        "• Small and marginal farmer families who own cultivable land.\n"
        "• Combined land holding ≤ 2 hectares (can vary by state).\n"
        "• Must be an Indian citizen.\n\n"
        "Benefit: ₹6,000/year in 3 equal installments directly to bank account.\n\n"
        "How to apply: Visit pmkisan.gov.in or your nearest Common Service Centre (CSC).\n\n"
        "⚠️  This is a DEMO response. Connect your watsonx Orchestrate instance for live answers."
    ),
    "ayushman": (
        "Ayushman Bharat — Pradhan Mantri Jan Arogya Yojana (PMJAY):\n"
        "• Covers families from SECC-2011 database (economically weaker sections).\n"
        "• Annual health cover of ₹5 lakh per family for secondary and tertiary care.\n"
        "• No premium payment required for beneficiaries.\n\n"
        "Documents: Aadhaar card, ration card, income certificate.\n\n"
        "Check eligibility: mera.pmjay.gov.in\n\n"
        "⚠️  This is a DEMO response. Connect your watsonx Orchestrate instance for live answers."
    ),
    "awas": (
        "Pradhan Mantri Awas Yojana (PMAY):\n"
        "• Urban: For EWS (income < ₹3L/yr), LIG (₹3–6L/yr), MIG-I (₹6–12L/yr), MIG-II (₹12–18L/yr).\n"
        "• Rural (PMAY-G): BPL families without a pucca house.\n\n"
        "Benefit: Subsidy on home loan interest (up to ₹2.67 lakh).\n\n"
        "Apply: pmaymis.gov.in (Urban) or pmayg.nic.in (Rural)\n\n"
        "⚠️  This is a DEMO response. Connect your watsonx Orchestrate instance for live answers."
    ),
    "sukanya": (
        "Sukanya Samriddhi Yojana:\n"
        "• For parents/guardians of a girl child below 10 years of age.\n"
        "• Minimum deposit: ₹250/year. Maximum: ₹1.5 lakh/year.\n"
        "• Current interest rate: ~8.2% p.a. (tax-free).\n"
        "• Matures after 21 years from account opening.\n\n"
        "Open at any post office or authorised bank.\n\n"
        "⚠️  This is a DEMO response. Connect your watsonx Orchestrate instance for live answers."
    ),
    "atal pension": (
        "Atal Pension Yojana (APY):\n"
        "• For unorganised sector workers aged 18–40 years.\n"
        "• Monthly pension of ₹1,000–₹5,000 after age 60.\n"
        "• Government co-contributes 50% of subscriber's contribution (up to ₹1,000/yr) for 5 years.\n\n"
        "Enrol through any bank branch or net banking.\n\n"
        "⚠️  This is a DEMO response. Connect your watsonx Orchestrate instance for live answers."
    ),
}

_DEMO_DEFAULT = (
    "I can answer questions about Indian government schemes such as:\n"
    "• PM Kisan Samman Nidhi\n"
    "• Ayushman Bharat (PMJAY)\n"
    "• Pradhan Mantri Awas Yojana (PMAY)\n"
    "• Sukanya Samriddhi Yojana\n"
    "• Atal Pension Yojana\n\n"
    "Please ask about eligibility, documents, or how to apply for any of these schemes.\n\n"
    "⚠️  DEMO MODE: Connect your IBM watsonx Orchestrate instance for live, personalised answers."
)


def _demo_ask(message: str) -> str:
    msg_lower = message.lower()
    for keyword, response in _DEMO_RESPONSES.items():
        if keyword in msg_lower:
            return response
    return _DEMO_DEFAULT


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------
app = FastAPI(
    title="Sarkari Yojana Navigator",
    description="AI-powered assistant for Indian government scheme eligibility queries",
    version="1.0.0",
)

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
async def root():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------
class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000,
                         description="User's eligibility question")


class ChatResponse(BaseModel):
    reply: str
    demo_mode: bool = False


# ---------------------------------------------------------------------------
# Chat endpoint
# ---------------------------------------------------------------------------
@app.post("/chat", response_model=ChatResponse)
async def chat(body: ChatRequest):
    """
    Forward the user's query to the watsonx Orchestrate agent.
    Falls back to demo mode if WXO is not configured.
    """
    logger.info(f"Chat request: {body.message[:80]}...")

    # Demo mode — no WXO configured
    if _demo_mode or _ask_agent_fn is None:
        answer = _demo_ask(body.message)
        return ChatResponse(reply=answer, demo_mode=True)

    # Live mode
    try:
        answer = _ask_agent_fn(body.message)
        logger.info("WXO response received successfully")
        return ChatResponse(reply=answer, demo_mode=False)

    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        body_text = exc.response.text[:300]
        logger.error(f"WXO HTTP error {status}: {body_text}")
        detail = f"Upstream WXO API error ({status}): {body_text}"
        raise HTTPException(status_code=502, detail=detail)

    except httpx.RequestError as exc:
        logger.error(f"Network error reaching IBM services: {exc}")
        raise HTTPException(
            status_code=503,
            detail=f"Could not reach IBM services. Check network connectivity. ({exc})",
        )

    except (ValueError, EnvironmentError) as exc:
        logger.error(f"Configuration/API error: {exc}")
        raise HTTPException(status_code=502, detail=str(exc))

    except Exception as exc:  # noqa: BLE001
        logger.error(f"Unexpected error: {exc}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Internal server error: {exc}",
        )


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------
@app.get("/health")
async def health():
    return JSONResponse({
        "status": "ok",
        "service": "Sarkari Yojana Navigator",
        "demo_mode": _demo_mode,
    })


# ---------------------------------------------------------------------------
# Status endpoint — shows config state without exposing secrets
# ---------------------------------------------------------------------------
@app.get("/status")
async def status():
    ibm_key_set = bool(os.environ.get("IBM_API_KEY", "").strip()
                       and not os.environ.get("IBM_API_KEY", "").startswith("your_"))
    wxo_url_set = bool(os.environ.get("WXO_INSTANCE_URL", "").strip()
                       and not os.environ.get("WXO_INSTANCE_URL", "").startswith("your_"))
    iam_url = os.environ.get("IAM_URL", "https://iam.cloud.ibm.com/identity/token")

    return JSONResponse({
        "IBM_API_KEY": "✅ set" if ibm_key_set else "❌ missing",
        "WXO_INSTANCE_URL": "✅ set" if wxo_url_set else "❌ missing",
        "IAM_URL": iam_url,
        "demo_mode": _demo_mode,
        "warnings": _startup_warnings,
    })


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import uvicorn

    logger.info("=" * 60)
    logger.info("  Sarkari Yojana Navigator")
    logger.info("  Open: http://localhost:8000")
    if _demo_mode:
        logger.info("  ⚠️  Running in DEMO MODE (WXO not configured)")
        logger.info("  Edit .env with real credentials for live mode")
    logger.info("=" * 60)

    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
