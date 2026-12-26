import os
from dotenv import load_dotenv
from sqlalchemy import JSON, Column, Float, Integer, MetaData, String, Table, create_engine
load_dotenv()
url = os.getenv("DATABASE_URL", "sqlite:///twiggy.db").replace("postgresql://", "postgresql+psycopg://")
engine = create_engine(url, connect_args={"timeout": 30} if url.startswith("sqlite") else {})
md = MetaData()
C, S, I, F = Column, String, Integer, Float
restaurants = Table("restaurants", md, C("id", S, primary_key=True), C("name", S), C("city", S), C("cuisine", S), C("lat", F), C("lng", F), C("rating", F), C("is_open", I))
dishes = Table("dishes", md, C("id", S, primary_key=True), C("restaurant_id", S, index=True), C("name", S), C("veg_type", S), C("jain_friendly", I), C("spice_level", I), C("allergens", JSON), C("price", I), C("prep_minutes", I), C("rating", F))
users = Table("users", md, C("id", I, primary_key=True), C("email", S, unique=True), C("password", S), C("token", S, index=True), C("diet", S), C("allergens", JSON), C("city", S), C("budget", I), C("cart", JSON), C("pending", JSON), C("version", I))
previews = Table("previews", md, C("id", S, primary_key=True), C("user_id", I), C("snapshot", JSON), C("expires", F), C("order_id", I))
orders = Table("orders", md, C("id", I, primary_key=True), C("user_id", I), C("items", JSON), C("total", I), C("created", F), C("cancelled", I))
