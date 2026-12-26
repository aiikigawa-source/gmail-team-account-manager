import csv
import io
import secrets
import string
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from .database import Base, engine, get_db
from .models import Profile
from .schemas import ProfileCreate, ProfileOut, ProfileUpdate, STATUSES

ROOT = Path(__file__).resolve().parent.parent
(ROOT / "data").mkdir(exist_ok=True)
Base.metadata.create_all(bind=engine)

app = FastAPI(title="Gmail Team Account Manager", version="0.1.0")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

@app.get("/", response_class=HTMLResponse)
def home():
    return (ROOT / "static" / "index.html").read_text(encoding="utf-8")

@app.get("/api/dashboard")
def dashboard(db: Session = Depends(get_db)):
    total = db.scalar(select(func.count()).select_from(Profile)) or 0
    rows = db.execute(select(Profile.status, func.count()).group_by(Profile.status)).all()
    return {"total": total, "by_status": {status: count for status, count in rows}}

@app.get("/api/profiles", response_model=list[ProfileOut])
def list_profiles(db: Session = Depends(get_db)):
    return list(db.scalars(select(Profile).order_by(Profile.id.desc())).all())

@app.post("/api/profiles", response_model=ProfileOut, status_code=201)
def create_profile(payload: ProfileCreate, db: Session = Depends(get_db)):
    if payload.status not in STATUSES:
        raise HTTPException(422, "Invalid status")
    item = Profile(**payload.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return item

@app.patch("/api/profiles/{profile_id}", response_model=ProfileOut)
def update_profile(profile_id: int, payload: ProfileUpdate, db: Session = Depends(get_db)):
    item = db.get(Profile, profile_id)
    if not item:
        raise HTTPException(404, "Profile not found")
    if payload.status not in STATUSES:
        raise HTTPException(422, "Invalid status")
    for key, value in payload.model_dump().items():
        setattr(item, key, value)
    db.commit()
    db.refresh(item)
    return item

@app.delete("/api/profiles/{profile_id}")
def delete_profile(profile_id: int, db: Session = Depends(get_db)):
    item = db.get(Profile, profile_id)
    if not item:
        raise HTTPException(404, "Profile not found")
    db.delete(item)
    db.commit()
    return {"ok": True}

@app.get("/api/tools/username")
def username_ideas(name: str):
    parts = ["".join(c.lower() for c in name if c.isalnum())]
    base = parts[0][:18] or "user"
    return {"suggestions": [f"{base}{secrets.randbelow(9000)+1000}" for _ in range(5)]}

@app.get("/api/tools/password")
def password_idea(length: int = 18):
    length = max(12, min(length, 64))
    alphabet = string.ascii_letters + string.digits + "!@#$%*-_"
    # Ensure character variety, then shuffle securely.
    chars = [secrets.choice(string.ascii_lowercase), secrets.choice(string.ascii_uppercase),
             secrets.choice(string.digits), secrets.choice("!@#$%*-_")]
    chars += [secrets.choice(alphabet) for _ in range(length - len(chars))]
    secrets.SystemRandom().shuffle(chars)
    return {"password": "".join(chars), "warning": "Generated locally; copy it to your password manager. It is not saved."}

@app.get("/api/export.csv")
def export_csv(db: Session = Depends(get_db)):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "full_name", "username_idea", "status", "notes", "created_at"])
    for p in db.scalars(select(Profile).order_by(Profile.id)).all():
        writer.writerow([p.id, p.full_name, p.username_idea, p.status, p.notes, p.created_at.isoformat()])
    output.seek(0)
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="gmail-team-profiles.csv"'})
