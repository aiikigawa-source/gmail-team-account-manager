import csv
import hashlib
import hmac
import io
import os
import secrets
import string
import time
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy import select, func
from sqlalchemy.orm import Session, joinedload

from .database import Base, engine, get_db
from .models import Profile, TeamUser, AssistedTask, ActivityLog, utcnow
from .schemas import LoginInput, TeamUserCreate, TeamUserOut, ProfileCreate, ProfileOut, ProfileUpdate, TaskUpdate, TaskOut

ROOT = Path(__file__).resolve().parent.parent
(ROOT / "data").mkdir(exist_ok=True)
Base.metadata.create_all(bind=engine)

SECRET_KEY = os.getenv("SESSION_SECRET") or secrets.token_urlsafe(48)
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"
COOKIE_NAME = "gtam_session"
signer = URLSafeTimedSerializer(SECRET_KEY, salt="gtam-session-v1")
LOGIN_ATTEMPTS = {}
app = FastAPI(title="Gmail Team Account Manager", version="0.2.0")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310_000)
    return "pbkdf2_sha256$310000$" + salt.hex() + "$" + digest.hex()

def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, rounds, salt_hex, digest_hex = encoded.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(rounds))
        return hmac.compare_digest(actual.hex(), digest_hex)
    except (ValueError, TypeError):
        return False

@app.on_event("startup")
def bootstrap_admin():
    username = os.getenv("ADMIN_USERNAME")
    password = os.getenv("ADMIN_PASSWORD")
    if username and password:
        with Session(engine) as db:
            existing = db.scalar(select(TeamUser).where(TeamUser.username == username))
            if not existing:
                db.add(TeamUser(username=username, password_hash=hash_password(password), role="admin"))
                db.commit()

def current_user(request: Request, db: Session = Depends(get_db)) -> TeamUser:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(401, "Silakan login terlebih dahulu")
    try:
        payload = signer.loads(token, max_age=12 * 60 * 60)
    except BadSignature:
        raise HTTPException(401, "Sesi tidak valid atau kedaluwarsa")
    user = db.get(TeamUser, payload.get("uid"))
    if not user or not user.is_active:
        raise HTTPException(401, "Akun tidak aktif")
    request.state.csrf = payload.get("csrf")
    return user

def require_csrf(request: Request, user: TeamUser = Depends(current_user)):
    supplied = request.headers.get("X-CSRF-Token", "")
    expected = getattr(request.state, "csrf", "")
    if not expected or not hmac.compare_digest(supplied, expected):
        raise HTTPException(403, "CSRF token tidak valid")
    return user

def admin_only(user: TeamUser = Depends(current_user)):
    if user.role != "admin":
        raise HTTPException(403, "Akses khusus admin")
    return user

def audit(db: Session, actor_id: int | None, action: str, detail: str = ""):
    db.add(ActivityLog(actor_id=actor_id, action=action, detail=detail[:1000]))
    db.commit()

@app.get("/", response_class=HTMLResponse)
def home():
    return (ROOT / "static" / "index.html").read_text(encoding="utf-8")

@app.get("/api/health")
def health():
    return {"ok": True, "service": "gmail-team-account-manager"}

@app.post("/api/auth/login")
def login(payload: LoginInput, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "unknown"
    now = time.time()
    attempts, since = LOGIN_ATTEMPTS.get(ip, (0, now))
    if now - since > 900:
        attempts, since = 0, now
    if attempts >= 10:
        raise HTTPException(429, "Terlalu banyak percobaan login. Coba lagi 15 menit.")
    user = db.scalar(select(TeamUser).where(TeamUser.username == payload.username))
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        LOGIN_ATTEMPTS[ip] = (attempts + 1, since)
        raise HTTPException(401, "Username atau password salah")
    LOGIN_ATTEMPTS.pop(ip, None)
    csrf = secrets.token_urlsafe(32)
    response.set_cookie(COOKIE_NAME, signer.dumps({"uid": user.id, "csrf": csrf}), httponly=True,
                        secure=COOKIE_SECURE, samesite="strict", max_age=43200, path="/")
    audit(db, user.id, "login", "Login berhasil")
    return {"id": user.id, "username": user.username, "role": user.role, "csrf_token": csrf}

@app.post("/api/auth/logout", dependencies=[Depends(require_csrf)])
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, path="/", httponly=True, secure=COOKIE_SECURE, samesite="strict")
    return {"ok": True}

@app.get("/api/auth/me")
def me(user: TeamUser = Depends(current_user)):
    return {"id": user.id, "username": user.username, "role": user.role}

@app.get("/api/dashboard")
def dashboard(user: TeamUser = Depends(current_user), db: Session = Depends(get_db)):
    total = db.scalar(select(func.count()).select_from(Profile)) or 0
    profile_rows = db.execute(select(Profile.status, func.count()).group_by(Profile.status)).all()
    task_rows = db.execute(select(AssistedTask.status, func.count()).group_by(AssistedTask.status)).all()
    return {"total": total, "by_status": {s: n for s, n in profile_rows},
            "tasks": {s: n for s, n in task_rows}, "role": user.role}

@app.get("/api/profiles", response_model=list[ProfileOut])
def list_profiles(user: TeamUser = Depends(current_user), db: Session = Depends(get_db)):
    return list(db.scalars(select(Profile).order_by(Profile.id.desc())).all())

@app.post("/api/profiles", response_model=ProfileOut, status_code=201, dependencies=[Depends(require_csrf)])
def create_profile(payload: ProfileCreate, user: TeamUser = Depends(current_user), db: Session = Depends(get_db)):
    item = Profile(**payload.model_dump())
    db.add(item)
    db.flush()
    audit(db, user.id, "profile_created", f"profile_id={item.id}")
    db.refresh(item)
    return item

@app.post("/api/profiles/import", dependencies=[Depends(require_csrf)])
def import_profiles(payload: dict, user: TeamUser = Depends(current_user), db: Session = Depends(get_db)):
    csv_text = payload.get("csv_text", "")
    if not isinstance(csv_text, str) or len(csv_text) > 1_000_000:
        raise HTTPException(400, "File CSV tidak valid atau terlalu besar (maksimum 1 MB)")
    reader = csv.DictReader(io.StringIO(csv_text))
    if not reader.fieldnames or "full_name" not in reader.fieldnames:
        raise HTTPException(400, "CSV harus memiliki kolom full_name")
    created = 0
    for row in reader:
        name = (row.get("full_name") or "").strip()
        if not name:
            continue
        db.add(Profile(full_name=name[:120], username_idea=(row.get("username_idea") or "")[:120],
                       notes=(row.get("notes") or "")[:2000], status="draft"))
        created += 1
        if created > 500:
            raise HTTPException(400, "Maksimum 500 baris per impor")
    db.flush()
    audit(db, user.id, "profiles_imported", f"count={created}")
    return {"created": created}

@app.patch("/api/profiles/{profile_id}", response_model=ProfileOut, dependencies=[Depends(require_csrf)])
def update_profile(profile_id: int, payload: ProfileUpdate, user: TeamUser = Depends(current_user), db: Session = Depends(get_db)):
    item = db.get(Profile, profile_id)
    if not item:
        raise HTTPException(404, "Profil tidak ditemukan")
    for key, value in payload.model_dump().items():
        setattr(item, key, value)
    audit(db, user.id, "profile_updated", f"profile_id={profile_id}")
    db.refresh(item)
    return item

@app.delete("/api/profiles/{profile_id}", dependencies=[Depends(require_csrf)])
def delete_profile(profile_id: int, user: TeamUser = Depends(current_user), db: Session = Depends(get_db)):
    item = db.get(Profile, profile_id)
    if not item:
        raise HTTPException(404, "Profil tidak ditemukan")
    db.delete(item)
    audit(db, user.id, "profile_deleted", f"profile_id={profile_id}")
    return {"ok": True}

@app.get("/api/tasks", response_model=list[TaskOut])
def list_tasks(user: TeamUser = Depends(current_user), db: Session = Depends(get_db)):
    return list(db.scalars(select(AssistedTask).options(joinedload(AssistedTask.profile)).order_by(AssistedTask.id.desc())).all())

@app.post("/api/profiles/{profile_id}/assisted-task", response_model=TaskOut, status_code=201, dependencies=[Depends(require_csrf)])
def create_assisted_task(profile_id: int, user: TeamUser = Depends(current_user), db: Session = Depends(get_db)):
    if not db.get(Profile, profile_id):
        raise HTTPException(404, "Profil tidak ditemukan")
    active = db.scalar(select(AssistedTask).where(AssistedTask.profile_id == profile_id,
                                                   AssistedTask.status.notin_({"completed", "blocked"})))
    if active:
        raise HTTPException(409, "Profil sudah memiliki tugas aktif")
    task = AssistedTask(profile_id=profile_id, assigned_to=user.id, created_by=user.id, status="prepared")
    db.add(task)
    db.flush()
    audit(db, user.id, "assisted_task_created", f"task_id={task.id}; profile_id={profile_id}")
    db.refresh(task)
    return task

@app.patch("/api/tasks/{task_id}", response_model=TaskOut, dependencies=[Depends(require_csrf)])
def update_task(task_id: int, payload: TaskUpdate, user: TeamUser = Depends(current_user), db: Session = Depends(get_db)):
    task = db.scalar(select(AssistedTask).options(joinedload(AssistedTask.profile)).where(AssistedTask.id == task_id))
    if not task:
        raise HTTPException(404, "Tugas tidak ditemukan")
    if user.role != "admin" and task.assigned_to not in (None, user.id):
        raise HTTPException(403, "Tugas ditugaskan kepada petugas lain")
    task.status = payload.status
    task.verification_note = payload.verification_note
    task.updated_at = utcnow()
    if payload.status == "completed":
        task.profile.status = "completed"
    elif payload.status in {"opened_google", "user_action_required"}:
        task.profile.status = "in_progress"
    elif payload.status == "verification_pending":
        task.profile.status = "verification_pending"
    audit(db, user.id, "assisted_task_updated", f"task_id={task_id}; status={payload.status}")
    db.refresh(task)
    return task

@app.get("/api/team", response_model=list[TeamUserOut])
def list_team(user: TeamUser = Depends(admin_only), db: Session = Depends(get_db)):
    return list(db.scalars(select(TeamUser).order_by(TeamUser.id)).all())

@app.post("/api/team", response_model=TeamUserOut, status_code=201, dependencies=[Depends(require_csrf)])
def create_team_user(payload: TeamUserCreate, user: TeamUser = Depends(admin_only), db: Session = Depends(get_db)):
    if db.scalar(select(TeamUser).where(TeamUser.username == payload.username)):
        raise HTTPException(409, "Username sudah digunakan")
    member = TeamUser(username=payload.username, password_hash=hash_password(payload.password), role="staff")
    db.add(member)
    db.flush()
    audit(db, user.id, "team_user_created", f"user_id={member.id}; role=staff")
    db.refresh(member)
    return member

@app.get("/api/audit")
def list_audit(user: TeamUser = Depends(admin_only), db: Session = Depends(get_db)):
    rows = db.scalars(select(ActivityLog).order_by(ActivityLog.id.desc()).limit(100)).all()
    return [{"id": r.id, "actor": r.actor.username if r.actor else "system", "action": r.action,
             "detail": r.detail, "created_at": r.created_at.isoformat()} for r in rows]

@app.get("/api/tools/username")
def username_ideas(name: str, user: TeamUser = Depends(current_user)):
    base = "".join(c.lower() for c in name if c.isalnum())[:18] or "user"
    return {"suggestions": [f"{base}{secrets.randbelow(9000)+1000}" for _ in range(5)]}

@app.get("/api/export.csv")
def export_csv(user: TeamUser = Depends(current_user), db: Session = Depends(get_db)):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "full_name", "username_idea", "status", "notes", "created_at"])
    for p in db.scalars(select(Profile).order_by(Profile.id)).all():
        writer.writerow([p.id, p.full_name, p.username_idea, p.status, p.notes, p.created_at.isoformat()])
    output.seek(0)
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="gmail-team-profiles.csv"'})
