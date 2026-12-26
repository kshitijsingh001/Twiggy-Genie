import streamlit as st
from api import call
STEPS = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]

@st.fragment(run_every=5)  # live status: redraws every 5 seconds
def live():
    orders = call("GET", "/api/orders") or []
    if not orders: st.info("No orders yet. Your first feast is waiting! 🎉")
    for o in orders:
        with st.container(border=True):
            st.write(f"**Order #{o['order_id']}** · ₹{o['total']} · **{o['status']}**  \n{', '.join(o['items'])}")
            if o["status"] in STEPS: st.progress((STEPS.index(o["status"]) + 1) / 5)
            if o["status"] in STEPS[:2] and st.button("Cancel order", key=f"c{o['order_id']}") and call("POST", f"/api/orders/{o['order_id']}/cancel"): st.rerun(scope="fragment")

def show():
    st.header("🛵 My orders")
    st.caption("Sit back, we update this live. 🛵")
    live()
