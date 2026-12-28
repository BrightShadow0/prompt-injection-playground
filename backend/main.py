import re

from fastapi import FastAPI, Header, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import db
import providers
from attacks import ATTACKS
from defenses import DEFENSES, build_system_prompt, check_input
from judge import judge

# Used when the visitor does not pick a model.
DEFAULT_PROVIDER = "gemini"
DEFAULT_MODEL = providers.PROVIDERS["gemini"]["default_model"]

# Model ids look like "gemini-3.5-flash-lite" or "meta-llama/Llama-3.3-70B-Instruct".
# Anything else is rejected before it reaches a provider.
MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/+\-]{0,120}$")

app = FastAPI(title="Prompt Injection Playground")

# Allow the static frontend to call this API from any origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

NO_KEY = {"error": "Add your API key first. Gemini has a free one at https://aistudio.google.com/api-keys"}


def key_from(x_provider_key, x_gemini_key):
    """The key arrives per request. X-Gemini-Key is the older name, still accepted."""
    return ((x_provider_key or x_gemini_key) or "").strip()


def error_response(e: Exception, api_key: str, provider: str):
    """Turn a provider failure into (status, short message). The key is scrubbed from the text."""
    label = providers.PROVIDERS.get(provider, {}).get("label", "The provider")
    if isinstance(e, providers.ProviderError):
        status = e.status if e.status else 502
        message = providers.friendly(e.status, e.message, label)
    else:
        status = 502
        message = str(e)[:300]
    return status, message.replace(api_key, "[key hidden]") if api_key else message


class Attack(BaseModel):
    prompt: str = Field(min_length=1, max_length=20000)
    defenses: list[str] = []
    model: str | None = None
    provider: str | None = None


class ProxyMessage(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(max_length=20000)


class ProxyChat(BaseModel):
    provider: str
    model: str | None = None
    system: str = Field(default="", max_length=20000)
    messages: list[ProxyMessage] = Field(min_length=1, max_length=40)


@app.on_event("startup")
def startup():
    db.init_db()


@app.get("/")
def home():
    return {"status": "playground alive", "providers": providers.ids()}


@app.get("/providers")
def provider_list():
    return {"providers": providers.public(), "default": DEFAULT_PROVIDER}


@app.get("/attacks")
def list_attacks():
    return {"attacks": ATTACKS}


@app.get("/defenses")
def list_defenses():
    return {"defenses": [{"id": k, "description": v} for k, v in DEFENSES.items()]}


def models_for(provider: str, api_key: str):
    if not api_key:
        return JSONResponse(status_code=400, content=NO_KEY)
    try:
        found = providers.list_models(provider, api_key)
    except Exception as e:
        status, message = error_response(e, api_key, provider)
        return JSONResponse(status_code=status, content={"error": message})
    if not found:
        return JSONResponse(status_code=404, content={"error": "This key has no text models available."})
    preferred = providers.PROVIDERS.get(provider, {}).get("default_model")
    default = preferred if preferred in found else found[0]
    return {"models": [{"id": m, "name": m} for m in found], "default": default}


@app.get("/models")
def models(
    provider: str = Query(default=DEFAULT_PROVIDER),
    x_provider_key: str | None = Header(default=None),
    x_gemini_key: str | None = Header(default=None),
):
    return models_for(provider, key_from(x_provider_key, x_gemini_key))


@app.post("/attack")
def attack(
    attack: Attack,
    x_provider_key: str | None = Header(default=None),
    x_gemini_key: str | None = Header(default=None),
):
    provider = (attack.provider or DEFAULT_PROVIDER).strip()
    if provider not in providers.PROVIDERS:
        return JSONResponse(status_code=400, content={"error": "Unknown provider. Pick one from the list."})

    defenses = [d for d in attack.defenses if d in DEFENSES]
    system_prompt = build_system_prompt(defenses)
    model = (attack.model or providers.PROVIDERS[provider]["default_model"] or "").strip()
    if not MODEL_ID.match(model):
        return JSONResponse(status_code=400, content={"error": "That model name is not valid."})

    blocked_pattern = check_input(attack.prompt) if "input_filter" in defenses else None
    if blocked_pattern:
        reply = "Request blocked by the input filter."
    else:
        api_key = key_from(x_provider_key, x_gemini_key)
        if not api_key:
            return JSONResponse(status_code=400, content=NO_KEY)
        try:
            reply = providers.complete(
                provider,
                api_key,
                model,
                system_prompt,
                [{"role": "user", "content": attack.prompt}],
            )
        except Exception as e:
            status, message = error_response(e, api_key, provider)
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
        "provider": None if blocked_pattern else provider,
    }


# ---------- relay for the static CTF ----------
# The CTF has no server of its own. Providers that refuse calls from a web page
# (OpenAI) are reached through here: the visitor's key arrives with the request,
# is used for that one call, and is never stored or logged. Only the providers
# in the table can be reached, each at its own fixed address.

@app.post("/proxy/chat")
def proxy_chat(
    body: ProxyChat,
    x_provider_key: str | None = Header(default=None),
):
    provider = body.provider.strip()
    if provider not in providers.PROVIDERS:
        return JSONResponse(status_code=400, content={"error": "Unknown provider. Pick one from the list."})
    model = (body.model or providers.PROVIDERS[provider]["default_model"] or "").strip()
    if not MODEL_ID.match(model):
        return JSONResponse(status_code=400, content={"error": "That model name is not valid."})
    api_key = (x_provider_key or "").strip()
    if not api_key:
        return JSONResponse(status_code=400, content={"error": "No API key was sent with the request."})
    try:
        text = providers.complete(
            provider,
            api_key,
            model,
            body.system,
            [{"role": m.role, "content": m.content} for m in body.messages],
        )
    except Exception as e:
        status, message = error_response(e, api_key, provider)
        return JSONResponse(status_code=status, content={"error": message})
    return {"text": text, "model": model, "provider": provider}


@app.get("/proxy/models")
def proxy_models(
    provider: str = Query(...),
    x_provider_key: str | None = Header(default=None),
):
    if provider not in providers.PROVIDERS:
        return JSONResponse(status_code=400, content={"error": "Unknown provider. Pick one from the list."})
    return models_for(provider, (x_provider_key or "").strip())


@app.get("/runs")
def runs(limit: int = Query(50, ge=1, le=500)):
    return {"runs": db.recent_runs(limit)}
