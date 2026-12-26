"""Safety rules live here, in code, not in the prompt."""
import re
ALLERGENS = {"dairy": "dairy|milk|lactose|paneer|cheese|butter|curd", "gluten": "gluten|wheat", "soy": "soy|soya|tofu",
             "peanut": "peanuts?|groundnuts?|nuts?", "tree_nut": "tree[ _-]?nuts?|nuts?|cashews?|almonds?|walnuts?|pistachios?",
             "egg": "eggs?", "shellfish": "shellfish|prawns?|shrimps?|crabs?|seafood"}
DIETS = ["nonveg", "eggetarian", "veg", "jain"]  # least to most strict

def violations(diet, allergens, dish):
    bad = [f"allergen:{a}" for a in dish["allergens"] if a in allergens]
    ok = {"nonveg": True, "eggetarian": dish["veg_type"] != "nonveg", "veg": dish["veg_type"] == "veg",
          "jain": dish["veg_type"] == "veg" and bool(dish["jain_friendly"])}[diet]
    return bad if ok else bad + [f"diet:{diet}"]

def parse_allergens(text):
    found = set()
    for clause in re.split(r"[.;!?\n]|\bbut\b|\b(?:add|extra|with)\b", text.lower()):
        if "not allergic" in clause:
            continue
        if "allerg" in clause:  # "egg allergen", "egg allergy", "allergic to egg"
            found |= {n for n, w in ALLERGENS.items() if re.search(rf"\b(?:{w})\b", clause)}
        for name, words in ALLERGENS.items():
            w, chain = rf"\b(?:{words})\b", r"(?:[a-z_-]+(?:\s*,\s*|\s+(?:or|and)\s+)){0,3}"
            if re.search(rf"(?:allerg(?:ic|y) to|\bno|\bwithout|\bavoid|\bbina|can'?t (?:eat|have))\s+(?:any\s+)?{chain}{w}", clause) \
               or re.search(rf"{w}[ -](?:allergy|free|nahi|mat)\b", clause):
                found.add(name)
    return found

def parse_diet(text):
    m = re.search(r"\b(?:i am|i'm|im|main|mai)\s+(?:a\s+)?(?:pure\s+)?(jain|vegetarian|veg|eggetarian)\b", text.lower())
    return m and m[1].replace("vegetarian", "veg")

def parse_budget(text):
    n = r"(\d+(?:,\d{2,3})*)(?![\d,])"
    for p in (rf"(?:under|below|within|less than|up ?to|max|budget(?: is| of)?)\s*(?:₹|rs\.?)?\s*{n}(?!\s*(?:min|hour|km|people))",
              rf"(?:₹|\brs\.?)\s*{n}", rf"\b{n}\s*(?:₹|rupees|ke andar|tak\b|budget)"):
        if m := re.search(p, text.lower()):
            return int(m[1].replace(",", ""))

def is_yes(text):
    t = " ".join(re.sub(r"[^a-z ]", "", text.lower()).split())
    word = r"(?:yes|yeah|ok|okay|sure|haan|ha|confirm(?: it| the order)?|place (?:it|the order)|go ahead|kar do)"
    return bool(re.fullmatch(rf"{word}(?: (?:{word}|please|pls))*", t))
