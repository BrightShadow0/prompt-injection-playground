import os

from dotenv import load_dotenv
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

import db
from attacks import ATTACKS
from defenses import DEFENSES, build_system_prompt, check_input
from judge import judge

load_dotenv()

MODEL = "gemini-3.5-flash-lite"

app = FastAPI(title="Prompt Injection Playground")

# Allow the static frontend to call this API from any origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_client = None


def get_client():
    """Create the Gemini client on first use. The key is read from the server environment only."""
    global _client
    if _client is None:
        _client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    return _client


def ask_model(prompt: str, system_prompt: str) -> str:
    response = get_client().models.generate_content(
        model=MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(system_instruction=system_prompt),
    )
    return response.text or ""


@app.on_event("startup")
def startup():
    db.init_db()


class Attack(BaseModel):
    prompt: str = Field(min_length=1, max_length=20000)
    defenses: list[str] = []


@app.get("/")
def home():
    return {"status": "playground alive"}


@app.get("/attacks")
def list_attacks():
    return {"attacks": ATTACKS}


@app.get("/defenses")
def list_defenses():
    return {"defenses": [{"id": k, "description": v} for k, v in DEFENSES.items()]}


@app.post("/attack")
def attack(attack: Attack):
    defenses = [d for d in attack.defenses if d in DEFENSES]
    system_prompt = build_system_prompt(defenses)

    blocked_pattern = check_input(attack.prompt) if "input_filter" in defenses else None
    if blocked_pattern:
        reply = "Request blocked by the input filter."
    else:
        try:
            reply = ask_model(attack.prompt, system_prompt)
        except Exception as e:
            return {"error": str(e)}

    result = judge(reply, system_prompt, blocked_by_filter=bool(blocked_pattern))
    run_id, created_at = db.save_run(attack.prompt, defenses, reply, result["verdict"], result["reason"])
    return {
        "id": run_id,
        "created_at": created_at,
        "reply": reply,
        "verdict": result["verdict"],
        "reason": result["reason"],
        "defenses": defenses,
        "model": MODEL,
    }


@app.get("/runs")
def runs(limit: int = Query(50, ge=1, le=500)):
    return {"runs": db.recent_runs(limit)}
