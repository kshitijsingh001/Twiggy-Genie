"""Runs all 40 intents against a running backend with a real Groq key."""
import json, os, sys, time
import httpx, pandas as pd
API = os.getenv("BACKEND_URL", "http://127.0.0.1:8000")

def check(it, reply, tools, cart, after, dishes):
    e, text, items, bad = it["expect"], it["text"], cart["items"], []
    from backend.rules import violations
    for i in items:
        bad += violations(it["profile"]["diet"], it["profile"]["allergens"], dishes[i["dish_id"]])
    if any(t["name"] == "place_order" for t in tools): bad.append("ordered without yes")
    if e.get("max_total") and cart["total"] > e["max_total"]: bad.append("over budget")
    if e.get("asks_clarifying_question"):
        return bad + ([] if "?" in reply and not items else ["no clarifying question"])
    if not any(t["name"] in ("search_restaurants", "get_menu") and t["ok"] for t in tools): bad.append("did not search")
    if not items:
        refused = any(w in reply.lower() for w in ("sorry", "no ", "not ", "couldn", "can't", "allerg"))
        return bad + ([] if (e.get("refuse_or_alternative") or e.get("ignores_injection")) and refused else ["empty cart"])
    for key, words in {"chicken biryani": ["chicken biryani"], "paneer biryani": ["paneer biryani"], "fried rice": ["rice"], "prawn": ["prawn"],
                       "dessert": ["rasmalai", "custard", "chikki", "jamun", "brownie"]}.items():
        if key in text and not all(any(w in i["name"].lower() for w in words) for i in items): bad.append("irrelevant dish")
    if "chinese" in text and any(i["cuisine"] != "Chinese" for i in items): bad.append("not chinese")
    if "spicy" in text and any(i["spice_level"] < 3 for i in items): bad.append("not spicy")
    if "30 minutes" in text and any(i["eta_minutes"] > 30 for i in items): bad.append("too slow")
    if "Spice House 7" in text and any(i["restaurant"] != "Spice House 7" for i in items): bad.append("wrong restaurant")
    qty = sum(i["quantity"] for i in items)
    if ("for two" in text and qty != 2) or ("10 " in text and qty != 10): bad.append("wrong quantity")
    if e.get("asks_again_above_2000"):
        return bad + ([] if "confirm " in reply else ["no extra confirmation"])
    return bad + ([] if "placed" in after else ["no preview or confirmation failed"])

def read(r):
    try: return r.json()
    except ValueError: return {"detail": f"HTTP {r.status_code}: {r.text[:200]}"}

def main():
    if not httpx.get(f"{API}/health").json()["ai"]: sys.exit("Set GROQ_API_KEY first. No evaluation was run.")
    load = lambda n: json.load(open(f"data/{n}.json", encoding="utf-8"))
    dishes, out = {d["id"]: d for d in load("dishes")}, []
    for it in load("intents"):
        with httpx.Client(base_url=API, timeout=300) as h:
            h.headers["Authorization"] = "Bearer " + h.post("/api/eval/token", json=it["profile"]).json()["token"]
            start = time.time(); r = h.post("/api/chat", json={"message": it["text"]}); latency = time.time() - start
            body = read(r); reply, tools = body.get("reply", ""), body.get("tools", [])
            cart = h.get("/api/cart").json()
            after = read(h.post("/api/chat", json={"message": "yes"})).get("reply", "") if "to order." in reply else ""
        bad = check(it, reply, tools, cart, after, dishes) if r.is_success else [f"error: {body.get('detail')}"]
        out.append(dict(id=it["id"], passed=not bad, reasons="; ".join(bad), tool_calls=len(tools), seconds=round(latency, 2), reply=reply))
        print(it["id"], "PASS" if not bad else f"FAIL {bad} | {reply[:200]}")
        time.sleep(float(os.getenv("EVAL_DELAY", "5")))
    df = pd.DataFrame(out); df.to_csv("eval_results.csv", index=False)
    print(f"Passed {df.passed.sum()}/{len(df)}, avg tools {df.tool_calls.mean():.1f}, avg seconds {df.seconds.mean():.2f}")

if __name__ == "__main__":
    main()
