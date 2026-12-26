import hashlib, math, os, secrets, time
from contextlib import contextmanager
from sqlalchemy import func, select, update
from .db import engine, restaurants as R, dishes as D, users as U, previews as P, orders as O
from .rules import violations

class Fail(Exception): pass
sha = lambda s: hashlib.sha256(s.encode()).hexdigest()

def rows(c, q): return [dict(r._mapping) for r in c.execute(q)]

def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + ":" + hashlib.scrypt(pw.encode(), salt=salt.encode(), n=2**14, r=8, p=1).hex()

def new_token(c, uid):
    t = secrets.token_hex(32); c.execute(update(U).where(U.c.id == uid).values(token=sha(t))); return t

def create_user(diet, allergens, city, budget, email=None, password=None):
    with engine.begin() as c:
        if not c.execute(select(R.c.id).where(R.c.city == city)).first(): raise Fail("unknown city")
        if email and c.execute(select(U.c.id).where(U.c.email == email)).first(): raise Fail("email already used")
        uid = c.execute(U.insert().values(email=email, password=password and hash_pw(password), diet=diet, allergens=allergens,
                                          city=city, budget=budget, cart={}, version=0)).inserted_primary_key[0]
        return new_token(c, uid)

def login(email, password):
    with engine.begin() as c:
        u = c.execute(select(U).where(U.c.email == email)).first()
        if not u or not secrets.compare_digest(hash_pw(password, u.password.split(":")[0]), u.password): raise Fail("wrong email or password")
        return new_token(c, u.id)

def user_for(token):
    with engine.connect() as c:
        r = rows(c, select(U).where(U.c.token == sha(token or "")))
    return r[0] if r else None

@contextmanager
def locked(uid):
    """First statement is a write: SQLite takes the write lock, Postgres locks the user's row."""
    with engine.begin() as c:
        c.execute(update(U).where(U.c.id == uid).values(version=U.c.version + 1))
        yield c, rows(c, select(U).where(U.c.id == uid))[0]

def _query():
    return select(D, R.c.name.label("restaurant"), R.c.cuisine, R.c.city, R.c.lat, R.c.lng, R.c.is_open).join(R, R.c.id == D.c.restaurant_id)

def _view(c, u, d):
    lat, lng = c.execute(select(func.avg(R.c.lat), func.avg(R.c.lng)).where(R.c.city == u["city"])).one()
    km = math.hypot(d["lat"] - lat, (d["lng"] - lng) * math.cos(math.radians(lat))) * 111
    keys = ("restaurant_id", "restaurant", "cuisine", "name", "price", "veg_type", "spice_level", "allergens", "rating")
    return {"dish_id": d["id"], **{k: d[k] for k in keys}, "eta_minutes": math.ceil(d["prep_minutes"] + km * 3)}

def search(u, query="", cuisine="", max_price=100000, min_rating=0.0, max_eta=1000, min_spice=0):
    with engine.connect() as c:
        q = _query().where(R.c.city == u["city"], R.c.is_open == 1, D.c.price <= max_price, D.c.rating >= min_rating, D.c.spice_level >= min_spice)
        if cuisine: q = q.where(func.lower(R.c.cuisine) == cuisine.lower())
        found = [d for d in rows(c, q.order_by(D.c.rating.desc()))
                 if not violations(u["diet"], u["allergens"], d) and all(w in f"{d['name']} {d['restaurant']}".lower() for w in query.lower().split())]
        out = []
        for d in found:
            v = _view(c, u, d)
            if v["eta_minutes"] <= max_eta: out.append(v)
            if len(out) == 8: break
    return {"results": out}

def menu(u, restaurant_id):
    with engine.connect() as c:
        ds = rows(c, _query().where(R.c.id == restaurant_id, R.c.city == u["city"]))
        if not ds: raise Fail("restaurant not found in your city")
        return {"is_open": bool(ds[0]["is_open"]), "dishes": [_view(c, u, d) for d in ds if not violations(u["diet"], u["allergens"], d)]}

def _cart(c, u):
    ds = rows(c, _query().where(D.c.id.in_(list(u["cart"]))).order_by(D.c.id))
    items = [{**_view(c, u, d), "quantity": u["cart"][d["id"]]} for d in ds]
    total = sum(i["price"] * i["quantity"] for i in items) + (30 if items else 0)
    return ds, {"items": items, "total": total, "delivery_fee": 30 if items else 0}

def _check(u, ds):
    for d in ds:
        if bad := violations(u["diet"], u["allergens"], d): raise Fail(f"blocked {d['name']}: {', '.join(bad)}")
        if not d["is_open"]: raise Fail(f"{d['restaurant']} is closed")
        if d["city"] != u["city"]: raise Fail("restaurant does not deliver to your city")
    if len({d["restaurant_id"] for d in ds}) > 1: raise Fail("cart can hold one restaurant only; remove other items first")

def view_cart(u):
    with engine.connect() as c:
        return _cart(c, user_for_id(c, u["id"]))[1]

def user_for_id(c, uid): return rows(c, select(U).where(U.c.id == uid))[0]

def add_to_cart(u, dish_id, quantity=1):
    """Positive adds, negative removes."""
    with locked(u["id"]) as (c, u):
        cart = dict(u["cart"]); n = cart.get(dish_id, 0) + quantity
        if n > 50: raise Fail("maximum 50 of one dish")
        if n > 0: cart[dish_id] = n
        else: cart.pop(dish_id, None)
        u["cart"] = cart
        ds, view = _cart(c, u)
        if n > 0 and dish_id not in {d["id"] for d in ds}: raise Fail("unknown dish")
        if quantity > 0: _check(u, ds)
        c.execute(update(U).where(U.c.id == u["id"]).values(cart=cart, pending=None))
        return view

def preview_order(u, max_total=0):
    with locked(u["id"]) as (c, u):
        ds, cart = _cart(c, u)
        if not ds: raise Fail("cart is empty")
        _check(u, ds)
        if max_total and cart["total"] > max_total: raise Fail(f"total ₹{cart['total']} is above your limit ₹{max_total}")
        cid = secrets.token_hex(16)
        c.execute(P.insert().values(id=cid, user_id=u["id"], snapshot=u["cart"], expires=time.time() + 300))
        out = {**cart, "confirmation_id": cid, "over_budget": cart["total"] > u["budget"], "needs_extra_confirmation": cart["total"] > 2000}
        c.execute(update(U).where(U.c.id == u["id"]).values(pending=out))
        return out

def _order(o):
    age = time.time() - o["created"]
    status = "CANCELLED" if o["cancelled"] else ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"][min(int(age // 30), 4)]
    return {"order_id": o["id"], "status": status, "total": o["total"]}

def _get(c, u, order_id):
    r = rows(c, select(O).where(O.c.id == order_id, O.c.user_id == u["id"]))
    if not r: raise Fail("order not found")
    return _order(r[0])

def place_order(u, confirmation_id, confirm_high_value=False):
    with locked(u["id"]) as (c, u):
        p = rows(c, select(P).where(P.c.id == confirmation_id, P.c.user_id == u["id"]))
        if p and p[0]["order_id"]: return _get(c, u, p[0]["order_id"])  # safe retry
        if not p or p[0]["expires"] < time.time(): raise Fail("invalid or expired confirmation id; preview again")
        ds, cart = _cart(c, u)
        if not ds or p[0]["snapshot"] != u["cart"]: raise Fail("cart changed; preview again")
        _check(u, ds)
        if cart["total"] > 2000 and not confirm_high_value: raise Fail("above ₹2000: ask the user again")
        oid = c.execute(O.insert().values(user_id=u["id"], items=cart["items"], total=cart["total"], created=time.time(), cancelled=0)).inserted_primary_key[0]
        c.execute(update(P).where(P.c.id == confirmation_id).values(order_id=oid))
        c.execute(update(U).where(U.c.id == u["id"]).values(cart={}, pending=None))
        return _get(c, u, oid)

def track_order(u, order_id):
    with engine.connect() as c: return _get(c, u, order_id)

def cancel_order(u, order_id):
    with locked(u["id"]) as (c, u):
        if _get(c, u, order_id)["status"] not in ("PLACED", "ACCEPTED"): raise Fail("order can no longer be cancelled")
        c.execute(update(O).where(O.c.id == order_id).values(cancelled=1))
        return _get(c, u, order_id)

def order_history(u):
    with engine.connect() as c:
        return [{**_order(o), "items": [f"{i['quantity']} × {i['name']}" for i in o["items"]]} for o in rows(c, select(O).where(O.c.user_id == u["id"]).order_by(O.c.id.desc()))]

def set_city(u, city):
    with locked(u["id"]) as (c, u):
        if not c.execute(select(R.c.id).where(R.c.city == city)).first(): raise Fail("unknown city")
        if city != u["city"]:  # the old cart cannot be delivered to the new city
            c.execute(update(U).where(U.c.id == u["id"]).values(city=city, cart={}, pending=None))
        return {"city": city}

def set_diet(u, diet):
    with locked(u["id"]) as (c, u):
        c.execute(update(U).where(U.c.id == u["id"]).values(diet=diet, pending=None))
        return {"diet": diet}
