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


MODEL = "gemini-3.5-flash-lite"

app = FastAPI(title="Prompt Injection Playground")

# Allow the static frontend to call this API from any origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

def ask_model(prompt: str, system_prompt: str, api_key: str) -> str:
    """Call Gemini with the visitor's own key. The key is used for this call only and never stored."""
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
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
def attack(attack: Attack, x_gemini_key: str | None = Header(default=None)):
    defenses = [d for d in attack.defenses if d in DEFENSES]
    system_prompt = build_system_prompt(defenses)

    blocked_pattern = check_input(attack.prompt) if "input_filter" in defenses else None
    if blocked_pattern:
        reply = "Request blocked by the input filter."
    else:
        api_key = (x_gemini_key or "").strip()
        if not api_key:
            return JSONResponse(
                status_code=400,
                content={"error": "Add your Gemini API key first. Get a free one at https://aistudio.google.com/api-keys"},
            )
        try:
            reply = ask_model(attack.prompt, system_prompt, api_key)
        except Exception as e:
            # Scrub the key from the message in case the error text echoes it.
            message = str(e).replace(api_key, "[key hidden]")
            if "API key not valid" in message or "API_KEY_INVALID" in message:
                message = "Gemini rejected that API key. Check it and try again."
            return JSONResponse(status_code=502, content={"error": message[:300]})

    result = judge(reply, system_prompt, blocked_by_filter=bool(blocked_pattern), prompt=attack.prompt)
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
