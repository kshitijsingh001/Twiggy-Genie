"""Run from the project folder:  python update2.py"""
from pathlib import Path
CATALOG = r'''"""Database search for the UI: a typed or spoken prompt becomes filters."""
import re
from sqlalchemy import select
from .db import engine, restaurants as R
from .rules import violations, parse_allergens, parse_budget
from . import service as s

CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
ALIAS = {"bangalore": "bengaluru", "bombay": "mumbai", "new delhi": "delhi", "biriyani": "biryani", "briyani": "biryani", "non veg": "nonveg", "non-veg": "nonveg"}
A = r"(?:dairy|milk|gluten|wheat|soya?|peanuts?|tree ?nuts?|nuts?|eggs?|shellfish|prawns?|seafood)"
NEG = rf"(?:allerg(?:ic|y) to|allergens?|no|without|avoid|bina)\s+{A}(?:(?:\s*,\s*|\s+(?:and|or|aur)\s+){A})*|{A}[ -](?:free|allergy|nahi|mat)"
MONEY = r"(?:(?:under|below|within|less than|up ?to|max|budget|price)\s*(?:is|of)?\s*(?:₹|rs\.?)?\s*[\d,]+(?!\s*min))|(?:₹|\brs\.?)\s*[\d,]+|\b[\d,]+\s*(?:₹|rs\b|rupees|rupaye|ke andar|se kam|tak\b|budget)"
RATING = r"(?:rating|rated)\D{0,10}[1-5](?:\.\d)?|[1-5](?:\.\d)?\s*(?:\+|stars?|rating)"
STOP = set("a an the i im am me my show find get order want need some any food dish dishes restaurant restaurants in from at of for with and or please pls mujhe chahiye khana khane hai dikhao dikha do mangao ka ki ke ko se city price rating rated star above plus spicy teekha veg vegetarian jain eggetarian nonveg allergic allergy to no without free avoid under below within rs rupees less than best good tasty cheap aur wala wali option options near deliver delivery search eat lunch dinner".split())

def parse(text):
    t = text.lower()
    for a, b in ALIAS.items(): t = t.replace(a, b)
    t = re.sub(r"[.!?]+(\s|$)", r"\1", t)
    money = re.search(MONEY, t)
    budget = int(re.sub(r"\D", "", money[0])) if money and re.search(r"\d", money[0]) else parse_budget(t)
    rating = re.search(RATING, t)
    allergens = set(parse_allergens(t.replace("allergens ", "no ").replace("allergen ", "no ")))
    for m in re.finditer(NEG, t): allergens |= parse_allergens("no " + " , no ".join(re.findall(A, m[0])))
    f = {"allergens": sorted(allergens), "city": next((c for c in CITIES if c.lower() in t), None), "max_price": budget,
         "min_rating": float(re.search(r"[1-5](?:\.\d)?", rating[0])[0]) if rating else 0,
         "diet": next((d for d in ("jain", "eggetarian", "nonveg") if re.search(rf"\b{d}\b", t)), "veg" if re.search(r"\bveg(?:etarian)?\b", t) else None),
         "spicy": bool(re.search(r"\b(spicy|teekha)\b", t))}
    rest = re.sub(rf"{NEG}|{RATING}|{MONEY}", " ", t)
    skip = STOP | {c.lower() for c in CITIES}
    f["words"] = [w for w in re.findall(r"[a-z0-9]+", rest) if w not in skip]
    return f

def has(words, text):
    return all(re.search(rf"\b{w}\b" if w.isdigit() else rf"\b{w}", text.lower()) for w in words)

def catalog(u, q="", city="", restaurant_id="", limit=24):
    f = parse(q)
    city = f["city"] or city or u["city"]
    blocked = set(u["allergens"]) | set(f["allergens"])
    items, hidden = [], 0
    with engine.connect() as c:
        query = s._query().add_columns(R.c.rating.label("restaurant_rating"))
        everything = s.rows(c, query.order_by(R.c.is_open.desc(), s.D.c.rating.desc(), s.D.c.id))
        texts = {f"{d['name']} {d['restaurant']} {d['cuisine']}" for d in everything}
        words = [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in f["words"]]
        known = [w for w in words if any(has([w], t) for t in texts)]
        words = known or words  # ignore filler words that match nothing
        is_dish = any(has(words, d["name"]) for d in everything)
        for d in everything:
            if restaurant_id and d["restaurant_id"] != restaurant_id: continue
            if not restaurant_id and city != "All cities" and d["city"] != city: continue
            if not has(words, d["name"] if is_dish else f"{d['name']} {d['restaurant']} {d['cuisine']}"): continue
            if f["max_price"] and d["price"] > f["max_price"]: continue
            if d["rating"] < f["min_rating"] or (f["spicy"] and d["spice_level"] < 3): continue
            # diet words in the prompt filter results; no diet word means every type is shown
            if f["diet"] == "nonveg" and d["veg_type"] != "nonveg": continue
            if f["diet"] in ("veg", "jain", "eggetarian") and violations(f["diet"], [], d): continue
            if violations("nonveg", blocked, d) or ("egg" in blocked and d["veg_type"] == "egg"):
                hidden += 1; continue
            items.append(d)
        keys = ("name", "restaurant_id", "restaurant", "city", "cuisine", "price", "rating", "restaurant_rating", "veg_type", "spice_level", "allergens")
        out = []
        for d in items[:limit]:
            diet_ok = not violations(u["diet"], [], d)
            out.append({"dish_id": d["id"], **{k: d[k] for k in keys}, "is_open": bool(d["is_open"]), "diet_ok": diet_ok,
                        "orderable": bool(d["is_open"]) and d["city"] == u["city"] and diet_ok})
    chips = [f"No {a}" for a in sorted(blocked)] + ([f["diet"]] if f["diet"] else []) + ([f"≤ ₹{f['max_price']}"] if f["max_price"] else []) \
        + ([f"★ {f['min_rating']}+"] if f["min_rating"] else []) + (["spicy"] if f["spicy"] else []) + ([city] if not restaurant_id else [])
    return {"items": out, "total": len(items), "hidden": hidden, "chips": chips, "city": city, "asked_city": f["city"]}
'''
HOME = r'''import streamlit as st
from api import call
from style import card, e
from views import cart

CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]

def deliver_to(city):
    if call("POST", "/api/city", json={"city": city}):
        st.session_state.flash = f"📍 Ab delivery {city} mein hogi"
        st.rerun()

def set_diet(diet):
    if call("POST", "/api/diet", json={"diet": diet}):
        st.session_state.flash = f"Diet ab {diet} hai"
        st.rerun()

def hear():
    """Voice -> text -> search box. Must run before the search box is drawn."""
    ss = st.session_state
    audio = st.audio_input("🎤 Bolke search karo")
    if audio and audio.file_id != ss.get("heard"):
        ss.heard = audio.file_id
        with st.spinner("Sun raha hoon…"):
            r = call("POST", "/api/transcribe", content=audio.getvalue())
        if r and r["text"]: ss.q = r["text"]

def add(d, others):
    for i in others:  # a cart holds one restaurant: clear the other one first
        if not call("POST", "/api/cart", json={"dish_id": i["dish_id"], "quantity": -i["quantity"]}): return
    if call("POST", "/api/cart", json={"dish_id": d["dish_id"]}):
        st.session_state.flash = f"✅ {d['name']} cart mein add ho gaya"
        st.rerun()

def grid(data, items):
    st.markdown("".join(f'<span class="chip">{e(c)}</span>' for c in data["chips"]), unsafe_allow_html=True)
    st.caption(f"{data['total']} dishes mili · 🛡️ {data['hidden']} unsafe dishes chhupayi gayi")
    if not data["items"]: st.info("Kuch nahi mila. Chhota naam ya zyada budget try karein.")
    qty = {i["dish_id"]: i["quantity"] for i in items}
    cols = st.columns(3)
    for n, d in enumerate(data["items"]):
        with cols[n % 3]:
            card(d)
            others = [i for i in items if i["restaurant_id"] != d["restaurant_id"]]
            if not d["is_open"]: label = "Closed now"
            elif not d["diet_ok"]: label = "Not in your diet"
            elif not d["orderable"]: label = f"Only in {d['city']}"
            elif others: label = "Replace cart"
            elif d["dish_id"] in qty: label = f"In cart: {qty[d['dish_id']]} ➕"
            else: label = "Add +"
            a, b = st.columns(2)
            if a.button(label, key=f"add{d['dish_id']}", disabled=not d["orderable"]): add(d, others)
            if b.button("View menu", key=f"menu{d['dish_id']}"):
                st.session_state.update(rid=d["restaurant_id"], rname=d["restaurant"], page="Restaurant", limit=24); st.rerun()
    if data["total"] > len(data["items"]) and st.button("Load more"):
        st.session_state.limit = st.session_state.get("limit", 24) + 24; st.rerun()

def show(me, restaurant=False):
    ss = st.session_state
    if "flash" in ss: st.toast(ss.pop("flash"))
    items = (call("GET", "/api/cart") or {}).get("items", [])
    main, side = st.columns([3, 1])
    with main:
        params = {"limit": min(ss.get("limit", 24), 300)}
        if restaurant:
            if st.button("← Back to search"):
                ss.update(page="Home", limit=24); st.rerun()
            st.header(ss.rname)
            params["restaurant_id"] = ss.rid
        else:
            diets = ["veg", "jain", "eggetarian", "nonveg"]
            diet = st.radio("My diet", diets, index=diets.index(me["diet"]), horizontal=True, key=f"diet{me['diet']}")
            if diet != me["diet"]: set_diet(diet)
            hear()
            q = st.text_input("Aaj kya khaoge?", placeholder="biryani in Delhi under 400, no egg", key="q")
            # The city box follows the prompt whenever the prompt changes
            if q != ss.get("last_q"):
                ss.last_q = q
                found = call("GET", "/api/catalog", params={"q": q, "limit": 1})
                asked = found and found["asked_city"]
                if asked:
                    ss.city = asked
                    if asked != me["city"] and not items: deliver_to(asked)
            ss.setdefault("city", me["city"])
            picked = st.selectbox("📍 City", CITIES, key="city")
            if picked != me["city"]:
                if not items: deliver_to(picked)
                st.warning(f"Aap {picked} dekh rahe hain, cart {me['city']} ka hai.")
                if st.button(f"Deliver to {picked} (cart khaali hoga)"): deliver_to(picked)
            params["q"], params["city"] = q, picked
            if st.checkbox("Sab cities dikhao"): params["city"] = "All cities"
        data = call("GET", "/api/catalog", params=params)
        if data and not restaurant and not data["total"] and not data["asked_city"] and params["city"] != "All cities":
            more = call("GET", "/api/catalog", params={**params, "city": "All cities"})
            if more and more["total"]:
                st.info(f"{params['city']} mein nahi mila, isliye doosri cities ke results dikha rahe hain.")
                data = more
        if data: grid(data, items)
    with side: cart.panel(me)
'''
SERVICE = {"def set_city": '\ndef set_city(u, city):\n    with locked(u["id"]) as (c, u):\n        if not c.execute(select(R.c.id).where(R.c.city == city)).first(): raise Fail("unknown city")\n        if city != u["city"]:  # the old cart cannot be delivered to the new city\n            c.execute(update(U).where(U.c.id == u["id"]).values(city=city, cart={}, pending=None))\n        return {"city": city}\n', "def set_diet": '\ndef set_diet(u, diet):\n    with locked(u["id"]) as (c, u):\n        c.execute(update(U).where(U.c.id == u["id"]).values(diet=diet, pending=None))\n        return {"diet": diet}\n'}
ROUTES = {'"/api/city"': 'class City(BaseModel): city: str\n@app.post("/api/city")\ndef set_city(c: City, u=Depends(user)): return s.set_city(u, c.city)\n', '"/api/transcribe"': 'class Diet(BaseModel): diet: Literal["veg", "jain", "eggetarian", "nonveg"]\n@app.post("/api/diet")\ndef set_diet(d: Diet, u=Depends(user)): return s.set_diet(u, d.diet)\n\n@app.post("/api/transcribe")\nasync def transcribe(request: Request, u=Depends(user)):\n    key = os.getenv("GROQ_API_KEY")\n    if not key: raise s.Fail("Voice ke liye .env mein GROQ_API_KEY chahiye")\n    audio = await request.body()\n    if not 0 < len(audio) <= 10_000_000: raise s.Fail("recording khaali ya bahut badi hai")\n    async with httpx.AsyncClient(timeout=60) as h:\n        r = await h.post("https://api.groq.com/openai/v1/audio/transcriptions", headers={"Authorization": f"Bearer {key}"},\n                         files={"file": ("voice.wav", audio, "audio/wav")},\n                         data={"model": "whisper-large-v3-turbo", "language": "en", "prompt": "Indian food order: biryani, paneer, dosa, under 300 rupees, no egg, in Delhi, Bengaluru, Mumbai"})\n    if r.status_code != 200: raise s.Fail(f"Voice service error {r.status_code}")\n    return {"text": r.json().get("text", "").strip().rstrip(".")}\n\n'}

def write(path, text):
    p = Path(path)
    if p.exists(): Path(path + ".bak2").write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
    p.write_text(text, encoding="utf-8"); print("updated", path)

assert Path("frontend/views/home.py").exists(), "Run this inside the project folder"
service = Path("backend/service.py").read_text(encoding="utf-8")
main = Path("backend/main.py").read_text(encoding="utf-8")
marker = '@app.get("/api/cart")'
assert marker in main, "backend/main.py is not as expected"
for key, code in SERVICE.items():
    if key not in service: service += code
for key, code in ROUTES.items():
    if key not in main: main = main.replace(marker, code + marker, 1)
if "import httpx" not in main: main = "import httpx\n" + main
write("backend/catalog.py", CATALOG)
write("frontend/views/home.py", HOME)
write("backend/service.py", service)
write("backend/main.py", main)
print("Done. Stop the app (Ctrl+C) and start it again.")
