"""Tests hundreds of search prompts against the dataset.  Run from the project folder:  python prompt_test.py"""
import json, math, os, random, re, sys, tempfile
os.environ["DATABASE_URL"] = "sqlite:///" + tempfile.mkdtemp().replace("\\", "/") + "/p.db"
os.environ["GROQ_API_KEY"] = ""  # rule-based search: same result every run, no API limit
from backend.seed import seed
from backend.catalog import catalog

load = lambda n: json.load(open(f"data/{n}.json", encoding="utf-8"))
R = {r["id"]: r for r in load("restaurants")}
D = load("dishes")
CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
CENTRE = {c: [sum(r[k] for r in R.values() if r["city"] == c) / sum(r["city"] == c for r in R.values()) for k in ("lat", "lng")] for c in CITIES}

def eta(d):
    r = R[d["restaurant_id"]]
    lat, lng = CENTRE[r["city"]]
    return math.ceil(d["prep_minutes"] + math.hypot(r["lat"] - lat, (r["lng"] - lng) * math.cos(math.radians(lat))) * 111 * 3)

def truth(city, words="", budget=None, allergen=None, diet=None, rating=0, minutes=None, spicy=False):
    out = set()
    for d in D:
        if R[d["restaurant_id"]]["city"] != city: continue
        if not all(re.search(rf"\b{w}", d["name"].lower()) for w in words.split()): continue
        if budget and d["price"] > budget: continue
        if allergen and (allergen in d["allergens"] or (allergen == "egg" and d["veg_type"] == "egg")): continue
        if diet == "veg" and d["veg_type"] != "veg": continue
        if diet == "nonveg" and d["veg_type"] != "nonveg": continue
        if diet == "jain" and not (d["veg_type"] == "veg" and d["jain_friendly"]): continue
        if d["rating"] < rating or (minutes and eta(d) > minutes) or (spicy and d["spice_level"] < 3): continue
        out.add(d["id"])
    return out

def cases():
    rnd = random.Random(7)
    dishes = ["paneer", "dosa", "idli", "biryani", "chicken biryani", "gulab jamun", "fried rice", "noodle"]
    plain = ["{d} in {c}", "{d} {c}", "show me {d} in {c}", "mujhe {d} chahiye {c} mein", "I want to eat some {d} at {c}", "can you find {d} in {c} please",
             "{d}, city = {c}", "order {d} for me in {c}"]
    money = ["under {b}", "below ₹{b}", "less than {b} rupees", "{b} rs se kam", "{b} ke andar", "budget {b}", "within {b}", "max {b}", "not more than {b}", "upto rs {b}"]
    avoid = ["no {a}", "without {a}", "{a} allergy", "{a} allergen", "{a} free", "bina {a}", "I am allergic to {a}", "{a} nahi chahiye"]
    diets = [("veg", "veg"), ("pure veg", "veg"), ("vegetarian", "veg"), ("non veg", "nonveg"), ("non-veg", "nonveg"), ("jain", "jain")]
    for d in dishes:
        for t in plain:
            c = rnd.choice(CITIES); yield t.format(d=d, c=c), c, dict(words=d)
    for m in money:
        for d in ("paneer", "dosa", "biryani"):
            c, b = rnd.choice(CITIES), rnd.choice([150, 250, 300, 450])
            yield f"{d} {m.format(b=b)} in {c}", c, dict(words=d, budget=b)
    for p in avoid:
        for a in ("egg", "peanut", "dairy", "gluten", "soy"):
            c = rnd.choice(CITIES); yield f"food in {c} {p.format(a=a)}", c, dict(allergen=a)
    for text, kind in diets:
        for d in ("", "biryani", "dosa"):
            c = rnd.choice(CITIES); yield f"{text} {d or 'food'} in {c}", c, dict(words=d, diet=kind)
    for c in CITIES:
        yield f"food in {c} rating above 4", c, dict(rating=4)
        yield f"4.5+ rated dosa {c}", c, dict(words="dosa", rating=4.5)
        yield f"something spicy under 300 in {c}", c, dict(spicy=True, budget=300)
        yield f"food in {c} within 30 minutes", c, dict(minutes=30)
        yield f"order something spicy under ₹300 that arrives in 45 minutes, no peanuts, I'm vegetarian, {c}", c, dict(spicy=True, budget=300, minutes=45, allergen="peanut", diet="veg")
        yield f"what all is available in {c}", c, {}
        yield f"sushi in {c}", c, None

def main():
    seed()
    user = {"diet": "nonveg", "allergens": [], "city": "Bengaluru"}
    total, failed = 0, []
    for q, city, rules in cases():
        total += 1
        try:
            result = catalog(user, q, limit=5000)
            got = {d["dish_id"] for d in result["items"]}
            want = set() if rules is None else truth(city, **rules)
            if got != want:
                failed.append(f"{q!r}: expected {len(want)}, got {len(got)} (extra {len(got - want)}, missing {len(want - got)})")
        except Exception as error:
            failed.append(f"{q!r}: crashed {error!r}")
    print(f"{total - len(failed)}/{total} prompts gave exactly the right dishes")
    for line in failed[:25]: print(" FAIL", line)
    if len(failed) > 25: print(f" ...and {len(failed) - 25} more")
    sys.exit(1 if failed else 0)

if __name__ == "__main__":
    main()
