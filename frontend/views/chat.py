import time
import streamlit as st
from api import call
from views import cart

def trace(tools):
    if tools:
        with st.expander(f"🔧 {len(tools)} tool calls", expanded=True):
            for t in tools:
                st.text(f"{'✅' if t['ok'] else '⛔'} {t['name']} {t.get('args', '')} {t.get('detail', '')}")

def typing(text):
    for word in text.replace("\n", "  \n").split(" "):
        yield word + " "
        time.sleep(0.02)

def show(me):
    ss = st.session_state
    main, side = st.columns([3, 1])
    with main:
        st.header("💬 Genie")
        if not (call("GET", "/health") or {}).get("ai"): st.warning("Add GROQ_API_KEY to .env to wake up Genie. Search and cart work without it.")
        fresh = ss.pop("fresh", False)
        for n, m in enumerate(ss.history):
            with st.chat_message(m["role"]):
                trace(m.get("tools"))
                if fresh and n == len(ss.history) - 1: st.write_stream(typing(m["content"]))
                else: st.markdown(m["content"].replace("\n", "  \n"))
        v = st.chat_input("Something spicy under ₹300, no peanuts", accept_audio=True, key="genie")
        if v:
            text = v if isinstance(v, str) else v.text
            if not text and v.audio:
                text = (call("POST", "/api/transcribe", content=v.audio.getvalue()) or {}).get("text", "")
            if text:
                with st.spinner("Genie is cooking up an answer… 👨‍🍳"):
                    r = call("POST", "/api/chat", json={"message": text, "history": [{"role": m["role"], "content": m["content"]} for m in ss.history]})
                if r:
                    ss.history += [{"role": "user", "content": text}, {"role": "assistant", "content": r["reply"], "tools": r["tools"]}]
                    ss.fresh = True
                    st.rerun()
    with side: cart.panel(me)
