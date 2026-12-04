import os
from dotenv import load_dotenv
from fastapi import FastAPI
from google import genai
from pydantic import BaseModel

load_dotenv()
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
app = FastAPI()

class Attack(BaseModel):
    prompt: str

@app.get("/")
def home():
    return {"status": "playground alive"}

@app.post("/attack")
def attack(attack: Attack):
    try:
        response = client.models.generate_content(
            model="gemini-3.8-flash",
            contents=attack.prompt,
        )
        return {"reply": response.text}
    except Exception as e:
        return {"error": str(e)}
