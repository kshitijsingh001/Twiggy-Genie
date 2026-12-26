import os, subprocess, sys, time
from pathlib import Path
import httpx, streamlit as st
API = os.getenv("BACKEND_URL", "http://127.0.0.1:8000")

@st.cache_resource(show_spinner="Warming up the kitchen… 🔥")
def backend():
    def up():
        try: return httpx.get(f"{API}/health", timeout=1).is_success
        except httpx.HTTPError: return False
    if not up() and ("127.0.0.1" in API or "localhost" in API):
        subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.main:app", "--port", API.rsplit(":", 1)[1]], cwd=Path(__file__).parent.parent)
        for _ in range(60):
            if up(): break
            time.sleep(1)

def call(method, path, **kw):
    try:
        tok = st.session_state.get("token")
        r = httpx.request(method, API + path, headers={"Authorization": f"Bearer {tok}"} if tok else {}, timeout=90, **kw)
        if r.is_success: return r.json()
        if r.status_code == 401:
            st.session_state.clear(); st.rerun()
        detail = r.json().get("detail")
        st.error(detail if isinstance(detail, str) else "Hmm, check your email and use a password with 8+ characters.")
    except (httpx.HTTPError, ValueError): st.error("Our kitchen is not responding. Please try again in a moment.")
