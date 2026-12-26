# Gmail Team Account Manager (PWA)

A mobile-first PWA for organizing Gmail account registration preparation and team account records. It does **not** automate Google signup, bypass CAPTCHA/OTP, or store Google passwords.

## Stack
- Python 3.11+ / FastAPI
- SQLite / SQLAlchemy
- Vanilla HTML, CSS and JavaScript
- Web App Manifest + Service Worker

## Run locally
```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000

## Features
- Dashboard and registration status tracking
- Team profile records (name, suggested username, status, notes)
- Username idea generator (suggestions only; availability must be checked at Google)
- Strong password generator (generated locally; never stored)
- CSV export
- Installable PWA with offline app shell

## Security notes
- Never enter or store Google passwords, OTPs, recovery codes, or CAPTCHA answers here.
- Use Google's official signup flow manually: https://accounts.google.com/signup
- For managed organizational accounts, use Google Workspace Admin and its supported provisioning tools.
- Before public deployment, add authentication, HTTPS, CSRF protections as appropriate, backups, and a persistent database volume.
