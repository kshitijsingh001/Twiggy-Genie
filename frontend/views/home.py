import streamlit as st
from api import call
from style import card, e
from views import cart

CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]

def deliver_to(city):
    if call("POST", "/api/city", json={"city": city}):
        st.session_state.flash = f"📍 Delivering to {city} now. Hungry yet?"
        st.rerun()

LABELS = {"": "🍽️ All", "veg": "🟢 Veg", "nonveg": "🔴 Non-veg", "jain": "🌿 Jain", "eggetarian": "🥚 Eggetarian"}

def open_section(name):  # a tap on a section shows that whole section
    st.session_state.q = ""
    st.session_state.limit = 24
    if name: call("POST", "/api/diet", json={"diet": name})

def switch_section(name):  # keep the search, move to the right section
    st.session_state.section = name
    call("POST", "/api/diet", json={"diet": name})

# A Google-style search box: type and press Enter, or tap the mic and speak
BOX_HTML = """<div class="box"><input id="q" placeholder="Feeling hungry, Search here"><button id="mic" title="Speak">🎤</button><button id="go" title="Search">🔍</button></div><small id="msg"></small>"""
BOX_CSS = """.box{display:flex;gap:6px;background:#fff;border:2px solid #f4511e;border-radius:30px;padding:6px 10px}
input{flex:1;border:0;outline:0;font-size:16px;background:transparent;color:#2b1d16}button{border:0;background:transparent;font-size:20px;cursor:pointer}small{color:#c2410c}"""
BOX_JS = """export default function ({ parentElement, data, setTriggerValue }) {
  const $ = (id) => parentElement.querySelector("#" + id);
  const input = $("q"), mic = $("mic"), msg = $("msg");
  if (input.dataset.q !== data.q) { input.value = data.q; input.dataset.q = data.q; }
  const search = () => { const text = input.value.trim(); if (text) setTriggerValue("query", text); };
  $("go").onclick = search;
  input.onkeydown = (e) => { if (e.key === "Enter") search(); };
  let rec = null;
  mic.onclick = () => {
    if (rec) { rec.stop(); return; }  // tap the tick to finish
    const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Speech) { msg.textContent = "Voice search works in Chrome or Edge."; return; }
    rec = new Speech(); rec.lang = "en-IN"; rec.interimResults = true;
    let heard = "";
    rec.onresult = (e) => { heard = Array.from(e.results, (r) => r[0].transcript).join(""); input.value = heard; };
    rec.onerror = () => { msg.textContent = "Could not hear you. Allow the mic and try again."; };
    rec.onend = () => { rec = null; mic.textContent = "🎤"; if (heard.trim()) { msg.textContent = ""; search(); } };
    mic.textContent = "✅"; msg.textContent = "Listening… tap ✅ when done"; rec.start();
  };
}"""
voice_box = st.components.v2.component("twiggy_search", html=BOX_HTML, css=BOX_CSS, js=BOX_JS)

def search_box():
    ss = st.session_state
    result = voice_box(data={"q": ss.get("q", "")}, key="search_box", on_query_change=lambda: None)
    if result.query:
        ss.update(q=result.query.strip().rstrip("."), limit=24)
        ss.last_q = None  # so that a city in the prompt is applied again
    if ss.get("q"):
        a, b = st.columns([5, 1])
        a.markdown(f"🔎 Results for **{e(ss.q)}**")
        if b.button("✖ Clear"):
            ss.update(q=""); st.rerun()
    return ss.get("q", "")

def add(d, others):
    for i in others:  # a cart holds one restaurant: clear the other one first
        if not call("POST", "/api/cart", json={"dish_id": i["dish_id"], "quantity": -i["quantity"]}): return
    if call("POST", "/api/cart", json={"dish_id": d["dish_id"]}):
        st.session_state.flash = f"✅ {d['name']} is in your cart. Yum! 🛒"
        st.rerun()

def grid(data, items):
    st.markdown("".join(f'<span class="chip">{e(c)}</span>' for c in data["chips"]), unsafe_allow_html=True)
    st.caption(f"{data['total']} dishes found · 🛡️ {data['hidden']} hidden to keep you safe")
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
            st.radio("Menu section", list(LABELS), format_func=LABELS.get, horizontal=True, key="section",
                     on_change=lambda: open_section(st.session_state.section))
            st.markdown("#### What are you craving? 😋")
            q = search_box()
            # A city named in the prompt selects itself in the city box
            if q != ss.get("last_q"):
                ss.last_q = q
                found = call("GET", "/api/catalog", params={"q": q, "limit": 1})
                if found and found["asked_city"]: ss.city = found["asked_city"]
            picked = st.selectbox("📍 City", CITIES, index=None, placeholder="Select your city", key="city")
            if not picked:
                st.info("👆 Please select your city, or type it in your search.")
            else:
                if picked != me["city"]:
                    if not items: deliver_to(picked)
                    st.warning(f"You are viewing {picked}, but your cart is from {me['city']}.")
                    if st.button(f"Deliver to {picked} (empties cart)"): deliver_to(picked)
                params.update(q=q, city=picked, section=ss.get("section", ""))
        if restaurant or params.get("city"):
            data = call("GET", "/api/catalog", params=params)
            if data and data["total"]: grid(data, items)
            elif data:
                st.subheader("No result found")
                if data["elsewhere"] and ss.get("section"):
                    st.warning(f"Oops! 🙈 You're searching in the {LABELS[ss.section]} section. Tap the right one below!")
                    for col, (name, n) in zip(st.columns(4), data["elsewhere"].items()):
                        col.button(f"{LABELS[name]} ({n})", key=f"go{name}", on_click=switch_section, args=(name,))
    with side: cart.panel(me)
