import streamlit as st
from api import call

def panel(me):
    st.subheader("🛒 Your cart")
    cart = call("GET", "/api/cart")
    if not cart or not cart["items"]:
        st.caption("Your cart is feeling lonely. Add something tasty! 🥺"); return
    for i in cart["items"]:
        a, b, c = st.columns([4, 1, 1])
        a.write(f"**{i['quantity']} × {i['name']}**  \n₹{i['price'] * i['quantity']} · {i['restaurant']}")
        for col, label, n in ((b, "➕", 1), (c, "➖", -1)):
            if col.button(label, key=label + i["dish_id"]) and call("POST", "/api/cart", json={"dish_id": i["dish_id"], "quantity": n}): st.rerun()
    st.metric("Total (with delivery)", f"₹{cart['total']}")
    q = st.session_state.get("q", "")
    found = call("GET", "/api/catalog", params={"q": q, "limit": 1}) if q else None
    limit = next((int(c.split("₹")[1]) for c in (found or {}).get("chips", []) if "₹" in c), None)
    if limit and cart["total"] > limit: st.warning(f"Psst! ₹{cart['total']} is above the ₹{limit} you asked for. 💸")
    if st.button("Preview order", type="primary") and call("POST", "/api/preview"): st.rerun()
    if p := me["pending"]:
        st.info(f"Preview ready: ₹{p['total']}")
        big = p["needs_extra_confirmation"]
        ok = not big or st.checkbox("This is above ₹2000. I am sure.")
        if st.button("✅ Confirm and place order", disabled=not ok):
            if o := call("POST", "/api/orders", json={"confirmation_id": p["confirmation_id"], "confirm_high_value": big}):
                st.toast(f"Order #{o['order_id']} placed 🎉"); st.rerun()
