import json
from pathlib import Path
from sqlalchemy import select
from .db import engine, md, restaurants, dishes

def seed():
    md.create_all(engine)
    root = Path(__file__).parent.parent / "data"
    with engine.begin() as c:
        for table in (restaurants, dishes):
            if c.execute(select(table).limit(1)).first():
                continue
            rows = json.loads((root / f"{table.name}.json").read_text(encoding="utf-8"))
            c.execute(table.insert(), [{k: r[k] for k in table.c.keys()} for r in rows])

if __name__ == "__main__":
    seed(); print("Database ready")
