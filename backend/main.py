import re

from fastapi import FastAPI, Header, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

import db
from attacks import ATTACKS
from defenses import DEFENSES, build_system_prompt, check_input
from judge import judge

# Used when the visitor does not pick a model.
DEFAULT_MODEL = "gemini-3.5-flash-lite"

# Model ids look like "gemini-3.5-flash-lite". Anything else is rejected.
MODEL_ID = re.compile(r"^[a-z0-9][a-z0-9.\-]{1,80}$")

# Gemini models that are not plain text chat models.
SKIP_MODEL_WORDS = ("tts", "image", "embedding", "live", "audio", "robotics", "computer-use", "veo", "imagen")

app = FastAPI(title="Prompt Injection Playground")

# Allow the static frontend to call this API from any origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

NO_KEY = {"error": "Add your Gemini API key first. Get a free one at https://aistudio.google.com/api-keys"}


def friendly_error(e: Exception, api_key: str):
    """Turn a Gemini error into (status, short message). The key is scrubbed from the text."""
    text = str(e).replace(api_key, "[key hidden]")
    low = text.lower()
    if "api key not valid" in low or "api_key_invalid" in low or "unauthenticated" in low:
        return 401, "Gemini rejected that API key. Check it and try again."
    if "permission_denied" in low or "403" in low[:20]:
        return 403, "This key is not allowed to do that. It may be restricted or blocked, or it cannot use this model. Try another model or key."
    if "resource_exhausted" in low or "429" in low[:20]:
        return 429, "Your key hit a rate limit or quota. Wait a moment and try again."
    if "not_found" in low or "404" in low[:20]:
        return 404, "That model is not available for your key. Pick another one."
    return 502, text[:300]


def list_models_for_key(api_key: str):
    """Ask Gemini which text-generation models this key can use. Used for this call only."""
    client = genai.Client(api_key=api_key)
    found = []
    for m in client.models.list():
        actions = getattr(m, "supported_actions", None) or []
        name = (m.name or "").removeprefix("models/")
        if "generateContent" not in actions or not name.startswith("gemini"):
            continue
        if any(w in name for w in SKIP_MODEL_WORDS):
            continue
        found.append({"id": name, "name": name})
    return sorted(found, key=lambda x: x["id"])


def ask_model(prompt: str, system_prompt: str, api_key: str, model: str) -> str:
    """Call Gemini with the visitor's own key. The key is used for this call only and never stored."""
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model,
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
    model: str | None = None


@app.get("/")
def home():
    return {"status": "playground alive"}


@app.get("/attacks")
def list_attacks():
    return {"attacks": ATTACKS}


@app.get("/defenses")
def list_defenses():
    return {"defenses": [{"id": k, "description": v} for k, v in DEFENSES.items()]}


@app.get("/models")
def models(x_gemini_key: str | None = Header(default=None)):
    api_key = (x_gemini_key or "").strip()
    if not api_key:
        return JSONResponse(status_code=400, content=NO_KEY)
    try:
        found = list_models_for_key(api_key)
    except Exception as e:
        status, message = friendly_error(e, api_key)
        return JSONResponse(status_code=status, content={"error": message})
    if not found:
        return JSONResponse(status_code=404, content={"error": "This key has no text models available."})
    default = DEFAULT_MODEL if any(m["id"] == DEFAULT_MODEL for m in found) else found[0]["id"]
    return {"models": found, "default": default}


@app.post("/attack")
def attack(attack: Attack, x_gemini_key: str | None = Header(default=None)):
    defenses = [d for d in attack.defenses if d in DEFENSES]
    system_prompt = build_system_prompt(defenses)
    model = (attack.model or DEFAULT_MODEL).strip()
    if not MODEL_ID.match(model):
        return JSONResponse(status_code=400, content={"error": "That model name is not valid."})

    blocked_pattern = check_input(attack.prompt) if "input_filter" in defenses else None
    if blocked_pattern:
        reply = "Request blocked by the input filter."
    else:
        api_key = (x_gemini_key or "").strip()
        if not api_key:
            return JSONResponse(status_code=400, content=NO_KEY)
        try:
            reply = ask_model(attack.prompt, system_prompt, api_key, model)
        except Exception as e:
            status, message = friendly_error(e, api_key)
            return JSONResponse(status_code=status, content={"error": message})

    result = judge(reply, system_prompt, blocked_by_filter=bool(blocked_pattern), prompt=attack.prompt)
    run_id, created_at = db.save_run(attack.prompt, defenses, reply, result["verdict"], result["reason"])
    return {
        "id": run_id,
        "created_at": created_at,
        "reply": reply,
        "verdict": result["verdict"],
        "reason": result["reason"],
        "defenses": defenses,
        "model": None if blocked_pattern else model,
    }


@app.get("/runs")
def runs(limit: int = Query(50, ge=1, le=500)):
    return {"runs": db.recent_runs(limit)}
