"""Run from the project folder:  python fix.py   (edits 3 existing files, safe to run twice)"""
from pathlib import Path

def edit(path, done, find, new_lines):
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    if done in text:
        return print("already fixed:", path)
    lines = text.split("\n")
    i = next((n for n, l in enumerate(lines) if find in l), None)
    assert i is not None, f"{path}: line not found: {find}"
    lines[i:i + 1] = new_lines(lines[i])
    p.write_text("\n".join(lines), encoding="utf-8")
    print("updated", path)

edit("backend/rules.py", 'if "allerg" in clause:', "for name, words in ALLERGENS.items():", lambda old: [
    '        if "allerg" in clause:  # "egg allergen", "egg allergy", "allergic to egg"',
    r'            found |= {n for n, w in ALLERGENS.items() if re.search(rf"\b(?:{w})\b", clause)}',
    old])
edit("backend/catalog.py", "allergens |= parse_allergens(t)\n", "allergens = set(parse_allergens(", lambda old: [
    old, "    allergens |= parse_allergens(t)"])
edit("backend/catalog.py", 'if "allerg" in t: rest', "rest = re.sub(", lambda old: [
    old, r'    if "allerg" in t: rest = re.sub(rf"\b{A}\b|\ballerg\w*", " ", rest)'])
edit("frontend/views/cart.py", "you asked for", 'cart["total"] > me["budget"]', lambda old: [
    '    q = st.session_state.get("q", "")',
    '    found = call("GET", "/api/catalog", params={"q": q, "limit": 1}) if q else None',
    '    limit = next((int(c.split("₹")[1]) for c in (found or {}).get("chips", []) if "₹" in c), None)',
    '    if limit and cart["total"] > limit: st.warning(f"Psst! ₹{cart[\'total\']} is above the ₹{limit} you asked for. 💸")'])
print("Done. Stop the app completely (Ctrl+C) and start it again.")
