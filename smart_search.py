"""Run from the project folder:  python smart_search.py   (edits backend/catalog.py only)"""
from pathlib import Path

HELPERS = '''# --- Smart search: the LLM only turns a sentence into filters. Results still come from the database. ---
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


'''

path = Path("backend/catalog.py")
text = path.read_text(encoding="utf-8")
if "def understand(" in text:
    raise SystemExit("Already applied.")
for anchor in ("import re\n", "def catalog(", "    f = parse(q)\n", "    def matches(d):\n"):
    assert anchor in text, f"catalog.py is not as expected, missing: {anchor!r}"
text = text.replace("import re\n", "import json\nimport os\nimport re\nfrom functools import lru_cache\nimport httpx\n", 1)
text = text.replace("parse_allergens, parse_budget", "parse_allergens, parse_budget, ALLERGENS", 1)
text = text.replace("def catalog(", HELPERS + "def catalog(", 1)
text = text.replace("    f = parse(q)\n", "    f = parse(q)\n    ai = understand(q)\n    if ai: merge(f, ai)\n", 1)
text = text.replace("    def matches(d):\n", "    def matches(d):\n        if ai: return ai_match(d, ai, f[\"diet\"])\n", 1)
path.write_text(text, encoding="utf-8")
print("Smart search added. Restart the app.")
