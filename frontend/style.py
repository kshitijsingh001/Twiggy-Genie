import html
import streamlit as st
CSS = """<style>
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,700;9..144,900&family=Plus+Jakarta+Sans:wght@400;600&display=swap');
.stApp{background:radial-gradient(circle at 10% 0,#ffe0c2,transparent 35%),radial-gradient(circle at 90% 10%,#ffd6de,transparent 30%),#fff8f0}
html,body,p,label,input,button{font-family:'Plus Jakarta Sans',sans-serif}
h1,h2,h3{font-family:'Fraunces',serif!important}
.hero{text-align:center;padding:1.5rem}.hero h1{font-size:clamp(2.4rem,6vw,4.5rem);background:linear-gradient(90deg,#f4511e,#d81b60,#ff8f00);-webkit-background-clip:text;color:transparent}
.stButton button,.stFormSubmitButton button{border-radius:30px;font-weight:600}
.card{background:#fff;border-radius:20px;overflow:hidden;box-shadow:0 8px 24px #7a2e0e1f;margin-bottom:8px}
.pic{height:110px;display:flex;align-items:center;justify-content:center;font-size:60px}
.body{padding:12px;min-height:150px;font-size:.85rem}.body b{font-size:1rem}
.chip{display:inline-block;background:#fff;border:1px solid #f4511e;color:#c2410c;border-radius:20px;padding:3px 12px;margin:3px;font-size:.8rem}
</style>"""
ART = [("biryani", "🍛"), ("pizza", "🍕"), ("burger", "🍔"), ("noodle", "🍜"), ("rice", "🍚"), ("dosa", "🥞"), ("idli", "🍘"), ("paneer", "🧀"), ("chicken", "🍗"), ("fish", "🐟"), ("prawn", "🦐"),
       ("salad", "🥗"), ("jamun", "🍮"), ("custard", "🍮"), ("rasmalai", "🍨"), ("brownie", "🍫"), ("chikki", "🥜"), ("lassi", "🥤"), ("coffee", "☕"), ("roll", "🌯"), ("soup", "🍲")]
e = html.escape

def apply(): st.markdown(CSS, unsafe_allow_html=True)

def card(d):
    emoji = next((icon for key, icon in ART if key in d["name"].lower()), "🍽️")
    hue = sum(map(ord, d["name"])) % 50
    status = "🟢 Open" if d["is_open"] else "🔴 Closed"
    st.markdown(f"""<div class="card"><div class="pic" style="background:linear-gradient(135deg,hsl({hue},95%,82%),hsl({hue + 20},90%,68%))">{emoji}</div>
<div class="body"><b>{e(d['name'])}</b><br>{e(d['restaurant'])} · {e(d['city'])}<br>★ {d['rating']} dish · ★ {d['restaurant_rating']} restaurant<br>
<b>₹{d['price']}</b> · {d['veg_type']} · {'🌶️' * d['spice_level']}<br>{status}<br><small>Contains: {e(', '.join(d['allergens']) or 'no listed allergens')}</small></div></div>""", unsafe_allow_html=True)