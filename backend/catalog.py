"""Database search for the UI: a typed or spoken prompt becomes filters."""
import json
import os
import math
import re
from functools import lru_cache
import httpx
from sqlalchemy import select
from .db import engine, restaurants as R
from .rules import violations, parse_allergens, parse_budget, ALLERGENS
from . import service as s

CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
ALIAS = {"bangalore": "bengaluru", "bombay": "mumbai", "new delhi": "delhi", "biriyani": "biryani", "briyani": "biryani", "non veg": "nonveg", "non-veg": "nonveg"}
A = r"(?:dairy|milk|gluten|wheat|soya?|peanuts?|tree ?nuts?|nuts?|eggs?|shellfish|prawns?|seafood)"
NEG = rf"(?:allerg(?:ic|y) to|allergens?|no|without|avoid|bina)\s+{A}(?:(?:\s*,\s*|\s+(?:and|or|aur)\s+){A})*|{A}[ -](?:free|allergy|nahi|mat)"
MONEY = r"(?:(?:not more than|no more than|under|below|within|less than|up ?to|max|budget|price)\s*(?:is|of)?\s*(?:₹|rs\.?)?\s*[\d,]+(?![\d,]|\s*min))|(?:₹|\brs\.?)\s*[\d,]+|\b[\d,]+\s*(?:₹|rs\b|rupees|rupaye|ke andar|se kam|tak\b|budget)"
RATING = r"(?:rating|rated)\D{0,10}[1-5](?:\.\d)?|[1-5](?:\.\d)?\s*(?:\+|stars?|rating)"
STOP = set("a an the i im am me my show find get order want need some any food dish dishes restaurant restaurants in from at of for with and or please pls mujhe chahiye khana khane hai dikhao dikha do mangao ka ki ke ko se city price rating rated star above plus spicy teekha veg vegetarian jain eggetarian nonveg allergic allergy to no without free avoid under below within rs rupees less than best good tasty cheap aur wala wali option options near deliver delivery search eat lunch dinner".split())

ETA = r"(?:(?:arrives?|delivered|delivery|deliver)\s*)?(?:in|within|under)?\s*(\d+)\s*(?:minutes|mins|min)\b"
STOP |= set("something anything pure order that which arrives arrive delivered delivery within in minutes hungry kuch jaldi khilao m s re ve".split())

STOP |= set("all available disease list what is are there everything anything can you give see have".split())

def parse(text):
    t = text.lower()
    for a, b in ALIAS.items(): t = t.replace(a, b)
    t = re.sub(r"[.!?]+(\s|$)", r"\1", t)
    money = re.search(MONEY, t)
    budget = int(re.sub(r"\D", "", money[0])) if money and re.search(r"\d", money[0]) else parse_budget(t)
    rating = re.search(RATING, t)
    allergens = set(parse_allergens(t.replace("allergens ", "no ").replace("allergen ", "no ")))
    allergens |= parse_allergens(t)
    for m in re.finditer(NEG, t): allergens |= parse_allergens("no " + " , no ".join(re.findall(A, m[0])))
    f = {"allergens": sorted(allergens), "city": next((c for c in CITIES if c.lower() in t), None), "max_price": budget,
         "min_rating": float(re.search(r"[1-5](?:\.\d)?", rating[0])[0]) if rating else 0,
         "diet": next((d for d in ("jain", "eggetarian", "nonveg") if re.search(rf"\b{d}\b", t)), "veg" if re.search(r"\bveg(?:etarian)?\b", t) else None),
         "spicy": bool(re.search(r"\b(spicy|teekha)\b", t))}
    minutes = re.search(ETA, t)
    f["minutes"] = int(minutes[1]) if minutes else None
    rest = re.sub(rf"{NEG}|{RATING}|{ETA}|{MONEY}", " ", t)
    if "allerg" in t: rest = re.sub(rf"\b{A}\b|\ballerg\w*", " ", rest)
    skip = STOP | {c.lower() for c in CITIES}
    f["words"] = [w for w in re.findall(r"[a-z0-9]+", rest) if w not in skip]
    return f

def has(words, text):
    return all(re.search(rf"\b{w}\b" if w.isdigit() else rf"\b{w}", text.lower()) for w in words)

SECTIONS = {"veg": lambda d: d["veg_type"] == "veg", "nonveg": lambda d: d["veg_type"] == "nonveg",
            "jain": lambda d: d["veg_type"] == "veg" and bool(d["jain_friendly"]), "eggetarian": lambda d: d["veg_type"] == "egg"}

# --- Smart search: the LLM only turns a sentence into filters. Results still come from the database. ---
@lru_cache(maxsize=1)
def menu_names():
    with engine.connect() as c:
        return tuple(sorted({n.split(" (")[0] for (n,) in c.execute(select(s.D.c.name).distinct())}))

@lru_cache(maxsize=256)
def _ask(q):
    system = ('Turn a food search into JSON with keys: dishes (list of exact names from MENU that fit, empty if any dish is fine), '
              'not_on_menu (true if the user wants a food that MENU does not have), restaurant (name or null), city (one of CITIES or null), '
              'max_price (number or null), min_rating (number or null), diet (veg, nonveg, jain, eggetarian or null), '
              'allergens (list from dairy, gluten, soy, peanut, tree_nut, egg, shellfish that must be AVOIDED), spicy (true or false). '
              'Understand any phrasing, Hinglish and speech-to-text mistakes. Set only what the user asked for. '
              f'CITIES: {CITIES}. MENU: {list(menu_names())}')
    r = httpx.post("https://api.groq.com/openai/v1/chat/completions", timeout=10,
                   headers={"Authorization": f"Bearer {os.getenv('GROQ_API_KEY')}"},
                   json={"model": os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"), "temperature": 0, "response_format": {"type": "json_object"},
                         "messages": [{"role": "system", "content": system}, {"role": "user", "content": q}]})
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]

def understand(q):
    """Returns checked filters, or None so that the rule-based search is used."""
    if not q.strip() or not os.getenv("GROQ_API_KEY"):
        return None
    try:
        d = json.loads(_ask(q))
        number = lambda v: v if isinstance(v, (int, float)) and v > 0 else None
        return {"dishes": {x for x in d.get("dishes") or [] if x in menu_names()},
                "not_on_menu": d.get("not_on_menu") is True,
                "restaurant": str(d.get("restaurant") or "").lower(),
                "city": d.get("city") if d.get("city") in CITIES else None,
                "max_price": number(d.get("max_price")), "min_rating": number(d.get("min_rating")),
                "diet": d.get("diet") if d.get("diet") in ("veg", "nonveg", "jain", "eggetarian") else None,
                "allergens": {a for a in d.get("allergens") or [] if a in ALLERGENS},
                "spicy": d.get("spicy") is True}
    except Exception as error:  # no network, rate limit or bad JSON
        print("smart search off:", type(error).__name__)
        return None

def merge(f, ai):
    f["allergens"] = sorted(set(f["allergens"]) | ai["allergens"])  # AI can only add safety filters
    f["city"] = f["city"] or ai["city"]
    f["max_price"] = f["max_price"] or ai["max_price"]
    f["min_rating"] = f["min_rating"] or ai["min_rating"] or 0
    f["diet"] = f["diet"] or ai["diet"]
    f["spicy"] = f["spicy"] or ai["spicy"]

def ai_match(d, ai, diet):
    if ai["not_on_menu"] and not ai["dishes"]:
        return False
    if ai["dishes"] and d["name"].split(" (")[0] not in ai["dishes"]:
        return False
    if ai["restaurant"] and ai["restaurant"] not in d["restaurant"].lower():
        return False
    if diet == "eggetarian":
        return d["veg_type"] != "nonveg"
    return not diet or SECTIONS[diet](d)


def catalog(u, q="", city="", restaurant_id="", limit=24, section=""):
    f = parse(q)
    ai = understand(q)
    if ai: merge(f, ai)
    city = city or f["city"] or u["city"]
    blocked = set(u["allergens"]) | set(f["allergens"])
    hidden, found = 0, []
    with engine.connect() as c:
        query = s._query().add_columns(R.c.rating.label("restaurant_rating"))
        everything = s.rows(c, query.order_by(R.c.is_open.desc(), s.D.c.rating.desc(), s.D.c.id))
    texts = {f"{d['name']} {d['restaurant']} {d['cuisine']}" for d in everything}
    # "idli, dosa or veg biryani": every part is its own search, results are combined
    searches = []
    for part in re.split(r",|\bor\b|\band\b|&", re.sub(rf"{NEG}|{RATING}|{ETA}|{MONEY}", " ", q.lower())):
        p = parse(part)
        words = [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in p["words"]]
        words = [w for w in words if any(has([w], t) for t in texts)] or words
        if words or p["diet"]: searches.append((words, p["diet"]))
    searches = searches or [([], None)]
    matchers = []
    for words, diet in searches:
        dish = any(has(words, d["name"]) for d in everything)
        # "idli dosa" names two dishes: if no single dish has all words, any one is enough
        loose = not dish and len(words) > 1 and all(any(has([w], d["name"]) for d in everything) for w in words)
        matchers.append((words, diet, dish, loose))

    def eta(d):  # prep time + travel from the city centre
        near = [x for x in everything if x["city"] == d["city"]]
        lat, lng = centres.setdefault(d["city"], (sum(x["lat"] for x in near) / len(near), sum(x["lng"] for x in near) / len(near)))
        return math.ceil(d["prep_minutes"] + math.hypot(d["lat"] - lat, (d["lng"] - lng) * math.cos(math.radians(lat))) * 111 * 3)
    centres = {}

    def matches(d):
        if f["words"] and set(f["words"]) <= {"sweet", "sweets", "dessert", "desserts", "desert", "meetha", "meethi", "mitha", "mithai"}:
            is_sweet = any(x in d["name"].lower() for x in ("jamun", "rasmalai", "custard", "brownie", "chikki"))
            return is_sweet and (f["diet"] not in ("veg", "jain", "nonveg") or SECTIONS[f["diet"]](d))
        if ai: return ai_match(d, ai, f["diet"])
        for words, diet, dish, loose in matchers:
            text = d["name"] if dish or loose else f"{d['name']} {d['restaurant']} {d['cuisine']}"
            ok = any(has([w], text) for w in words) if loose else has(words, text)
            if ok and (not diet or (SECTIONS[diet](d) if diet != "eggetarian" else d["veg_type"] != "nonveg")): return True
        return False

    for d in everything:
        if restaurant_id and d["restaurant_id"] != restaurant_id: continue
        if not restaurant_id and city != "All cities" and d["city"] != city: continue
        if not matches(d): continue
        if f["minutes"] and eta(d) > f["minutes"]: continue
        if f["max_price"] and d["price"] > f["max_price"]: continue
        if d["rating"] < f["min_rating"] or (f["spicy"] and d["spice_level"] < 3): continue
        if violations("nonveg", blocked, d) or ("egg" in blocked and d["veg_type"] == "egg"):
            hidden += 1; continue
        found.append(d)
    items = [d for d in found if not section or SECTIONS[section](d)]
    elsewhere = {} if items else {k: n for k, ok in SECTIONS.items() if (n := sum(ok(d) for d in found))}
    keys = ("name", "restaurant_id", "restaurant", "city", "cuisine", "price", "rating", "restaurant_rating", "veg_type", "spice_level", "allergens")
    out = []
    for d in items[:limit]:
        diet_ok = not violations(u["diet"], [], d)
        out.append({"dish_id": d["id"], **{k: d[k] for k in keys}, "is_open": bool(d["is_open"]), "diet_ok": diet_ok,
                    "orderable": bool(d["is_open"]) and d["city"] == u["city"] and diet_ok})
    chips = [f"No {a}" for a in sorted(blocked)] + ([f["diet"]] if f["diet"] else []) + ([f"≤ ₹{f['max_price']}"] if f["max_price"] else []) \
        + ([f"★ {f['min_rating']}+"] if f["min_rating"] else []) + (["spicy"] if f["spicy"] else []) + ([f"⏱ {f['minutes']} min"] if f["minutes"] else []) + ([city] if not restaurant_id else [])
    return {"items": out, "total": len(items), "elsewhere": elsewhere, "hidden": hidden, "chips": chips, "city": city, "asked_city": f["city"]}
