import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import streamlit as st
from api import backend, call
import style
from views import chat, home, orders, welcome

st.set_page_config("Twiggy", "🍛", layout="wide")
style.apply(); backend()
ss = st.session_state
if "token" not in ss:
    welcome.show(); st.stop()
if me := call("GET", "/api/me"):
    cols = st.columns([3, 1, 1, 1, 1])
    cols[0].markdown("## 🍛 Twiggy")
    for col, (label, page) in zip(cols[1:], [("Home", "Home"), ("Genie", "Genie"), ("My orders", "Orders")]):
        active = ss.get("page", "Home") == page
        if col.button(label, key=f"nav{page}", type="primary" if active else "secondary"):
            ss.update(page=page, limit=24)
            if page == "Home": ss.update(q="")
            st.rerun()
    if cols[4].button("Log out"): ss.clear(); st.rerun()
    st.caption(f"{me['diet']} · blocked: {', '.join(me['allergens']) or 'none'} · budget ₹{me['budget']}")
    page = ss.get("page", "Home")
    if page == "Genie": chat.show(me)
    elif page == "Orders": orders.show()
    else: home.show(me, page == "Restaurant")
