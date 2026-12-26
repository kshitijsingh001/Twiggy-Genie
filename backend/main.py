import httpx
import os
from contextlib import asynccontextmanager
from typing import Literal
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from . import agent, service as s
from .catalog import catalog
from .mcp_server import mcp
from .seed import seed

@asynccontextmanager
async def lifespan(_):
    seed()
    async with mcp.session_manager.run():
        yield

app = FastAPI(title="Twiggy Commerce API", lifespan=lifespan)
Allergen = Literal["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"]
class Profile(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    allergens: list[Allergen] = []
    city: str
    budget: int = Field(500, gt=0)
class Signup(Profile):
    email: str = Field(pattern=r"^\S+@\S+\.\S+$")
    password: str = Field(min_length=8)
class Login(BaseModel): email: str; password: str
class Item(BaseModel): dish_id: str; quantity: int = 1
class Confirm(BaseModel): confirmation_id: str; confirm_high_value: bool = False
class Msg(BaseModel): message: str = Field(min_length=1, max_length=1000); history: list[dict] = []

@app.exception_handler(s.Fail)
async def fail(_, e): return JSONResponse({"detail": str(e)}, 400)

def token(authorization: str = Header("")): return authorization.removeprefix("Bearer ")
def user(t: str = Depends(token)):
    if u := s.user_for(t): return u
    raise HTTPException(401, "unauthorized")

@app.get("/health")
def health(): return {"ok": True, "ai": bool(os.getenv("GROQ_API_KEY"))}
@app.post("/api/eval/token")
def eval_token(p: Profile): return {"token": s.create_user(**p.model_dump())}
@app.post("/api/signup")
def signup(p: Signup): return {"token": s.create_user(**p.model_dump())}
@app.post("/api/login")
def login(p: Login): return {"token": s.login(p.email, p.password)}
@app.get("/api/me")
def me(u=Depends(user)): return {k: u[k] for k in ("diet", "allergens", "city", "budget", "pending")}
@app.get("/api/restaurants")
def search(query: str = "", cuisine: str = "", max_price: int = 100000, min_rating: float = 0, u=Depends(user)): return s.search(u, query, cuisine, max_price, min_rating)
@app.get("/api/restaurants/{rid}/menu")
def menu(rid: str, u=Depends(user)): return s.menu(u, rid)
@app.get("/api/catalog")
def browse(q: str = "", city: str = "", restaurant_id: str = "", limit: int = Query(24, ge=1, le=300), section: Literal["", "veg", "nonveg", "jain", "eggetarian"] = "", u=Depends(user)): return catalog(u, q[:200], city, restaurant_id, limit, section)
@app.get("/api/orders")
def history(u=Depends(user)): return s.order_history(u)
class City(BaseModel): city: str
@app.post("/api/city")
def set_city(c: City, u=Depends(user)): return s.set_city(u, c.city)
class Diet(BaseModel): diet: Literal["veg", "jain", "eggetarian", "nonveg"]
@app.post("/api/diet")
def set_diet(d: Diet, u=Depends(user)): return s.set_diet(u, d.diet)

@app.post("/api/transcribe")
async def transcribe(request: Request, u=Depends(user)):
    key = os.getenv("GROQ_API_KEY")
    if not key: raise s.Fail("Voice ke liye .env mein GROQ_API_KEY chahiye")
    audio = await request.body()
    if not 0 < len(audio) <= 10_000_000: raise s.Fail("recording khaali ya bahut badi hai")
    async with httpx.AsyncClient(timeout=60) as h:
        r = await h.post("https://api.groq.com/openai/v1/audio/transcriptions", headers={"Authorization": f"Bearer {key}"},
                         files={"file": ("voice.wav", audio, "audio/wav")},
                         data={"model": "whisper-large-v3-turbo", "language": "en", "prompt": "Indian food order: biryani, paneer, dosa, under 300 rupees, no egg, in Delhi, Bengaluru, Mumbai"})
    if r.status_code != 200: raise s.Fail(f"Voice service error {r.status_code}")
    return {"text": r.json().get("text", "").strip().rstrip(".")}

@app.get("/api/cart")
def cart(u=Depends(user)): return s.view_cart(u)
@app.post("/api/cart")
def add(i: Item, u=Depends(user)): return s.add_to_cart(u, i.dish_id, i.quantity)
@app.post("/api/preview")
def preview(u=Depends(user)): return s.preview_order(u)
@app.post("/api/orders")
def place(c: Confirm, u=Depends(user)): return s.place_order(u, c.confirmation_id, c.confirm_high_value)
@app.get("/api/orders/{oid}")
def track(oid: int, u=Depends(user)): return s.track_order(u, oid)
@app.post("/api/orders/{oid}/cancel")
def cancel(oid: int, u=Depends(user)): return s.cancel_order(u, oid)
@app.post("/api/chat")
async def chat(m: Msg, request: Request, t: str = Depends(token), u=Depends(user)):
    base = os.getenv("SELF_URL") or f"http://127.0.0.1:{request.scope['server'][1]}"
    return await agent.chat(t, m.message, m.history, base)

app.mount("/", mcp.streamable_http_app())  # serves /mcp
