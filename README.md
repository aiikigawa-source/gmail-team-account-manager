# Gmail Team Account Manager

A mobile-first PWA for a team to prepare and track user-assisted Gmail registration. This application is **not** a mass account creator and does not automate Google's signup submission, CAPTCHA, OTP, phone verification, or other anti-abuse controls.

## Assisted team workflow
1. Admin provisions staff accounts.
2. Staff add team-member records manually or import a CSV.
3. Staff create an assisted task for a member.
4. Staff open Google's official signup page.
5. The account holder completes Google's form and all required checks themselves.
6. Staff record progress and mark the task complete only after the person confirms completion.

The app never asks for or stores Google passwords, OTPs, recovery codes, or CAPTCHA responses.

## Stack
- Python 3.11+ / FastAPI
- SQLite / SQLAlchemy
- Vanilla HTML, CSS, JavaScript
- PWA manifest + service worker
- Signed HttpOnly session cookie, CSRF header, PBKDF2 password hashing

## Local setup
```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Set environment variables before starting:
```bash
export ADMIN_USERNAME=admin
export ADMIN_PASSWORD='replace-with-a-unique-password-of-at-least-16-chars'
export SESSION_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export COOKIE_SECURE=false
uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000. The first startup creates the admin account if it does not already exist. For production, set `COOKIE_SECURE=true` and serve only through HTTPS.

## CSV import
Required header: `full_name`
Optional headers: `username_idea,notes`
Maximum upload size: 1 MB; maximum rows per import: 500.

## API overview
- `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`
- `GET/POST /api/profiles`, `POST /api/profiles/import`
- `POST /api/profiles/{id}/assisted-task`
- `GET /api/tasks`, `PATCH /api/tasks/{id}`
- `GET/POST /api/team` (admin only)
- `GET /api/audit` (admin only)
- `GET /api/export.csv`

All write requests after login require the `X-CSRF-Token` header. The browser UI handles this token.

## Production checklist
- Use HTTPS and set `COOKIE_SECURE=true`.
- Set a long random `SESSION_SECRET`; keep it out of Git.
- Use a persistent, access-controlled disk for SQLite; back up the database.
- Configure reverse-proxy rate limits for login and request size limits.
- Restrict VPS firewall access; update dependencies regularly.
- For multiple application workers or higher concurrency, migrate SQLite to PostgreSQL.
- Add operational monitoring and a tested backup/restore procedure.

## Google policy boundary
Use only Google's official signup flow: https://accounts.google.com/signup. This product provides team records, task queues, and manual status tracking. It intentionally does not automate account creation, solve CAPTCHA, intercept verification codes, simulate phone verification, or evade Google's limits.
