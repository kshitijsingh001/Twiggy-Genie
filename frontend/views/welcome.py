import streamlit as st
from api import call

def show():
    st.markdown('<div class="hero"><h1>Welcome to Twiggy</h1><h3>Your food app. You bring the hunger, we bring the plate. 🍜</h3><p style="font-size:2rem">🍕 🍛 🥗 🍔 🍨</p></div>', unsafe_allow_html=True)
    _, mid, _ = st.columns([1, 2, 1])
    login, signup = mid.tabs(["Log in", "Create account"])
    body = path = None
    with login.form("login"):
        email, pw = st.text_input("Email", key="le"), st.text_input("Password", type="password", key="lp")
        if st.form_submit_button("Log in", type="primary"): body, path = {"email": email, "password": pw}, "/api/login"
    with signup.form("signup"):
        email, pw = st.text_input("Email", key="se"), st.text_input("Password (8+ characters)", type="password", key="sp")
        diet = st.selectbox("Diet", ["veg", "jain", "eggetarian", "nonveg"], key="diet")
        city = st.selectbox("City", ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"])
        allergens = st.multiselect("Allergens", ["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"])
        budget = st.number_input("Budget ₹", 100, 10000, 500)
        if st.form_submit_button("Create account", type="primary"):
            body, path = dict(email=email, password=pw, diet=diet, city=city, allergens=allergens, budget=budget), "/api/signup"
    if body and (r := call("POST", path, json=body)):
        st.session_state.update(token=r["token"], page="Home", history=[], logs=[]); st.rerun()
