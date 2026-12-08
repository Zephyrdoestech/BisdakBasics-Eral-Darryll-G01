# Bisdak Basics

**Learn practical Cebuano. Build real connections.** Bisdak Basics is a Django web application for learning everyday Cebuano (Bisaya), guided by Bito the flying fish.

- **Deployment Link:** [https://bisdak-basics.onrender.com/](https://bisdak-basics.onrender.com/)
- **GitHub Repository:** [https://github.com/Zephyrdoestech/BisdakBasics-Eral-Darryll-G01](https://github.com/Zephyrdoestech/BisdakBasics-Eral-Darryll-G01)
- **Final SDD:** [docs/BisdakBasics-Eral-Darryll-G01-SDD.pdf](docs/BisdakBasics-Eral-Darryll-G01-SDD.pdf)

## Test Accounts (Deployed Site)

Use these non-privileged test credentials to verify both roles on the live site:

| Role | Username | Email | Password | Sign-in URL |
| --- | --- | --- | --- | --- |
| **Learner** | `learner.test` | `learner.test@bisdakbasics.local` | `LearnerTest123!` | `/accounts/login/` |
| **Administrator** | `admin.test` | `admin.test@bisdakbasics.local` | `AdminTest123!` | `/accounts/admin-login/` |

## What Is Implemented

- **Accounts & Role-Based Access Control:** Learner registration, username-or-email login, administrator-only sign-in (`/accounts/admin-login/`), private profile editing (`full_name`, `email`, `contact_number`, `location`, `learning_goal`), streak/XP/milestone display, and POST-only logout.
- **Interactive Sequential Learning Path:** Duolingo-style winding lesson trail with sequential lesson unlocking, phrase-by-phrase unlocking, progress bars, milestone chest, and trail trophy.
- **Situational Lessons & Speaking Practice:** Seeded Cebuano lessons (`Greetings`, `Ordering Food`, `Asking for Directions`, `Market transactions`) with English translations, native-speaker audio support (plus browser Web Speech API preview fallback), local-only browser `MediaRecorder` pronunciation recording & replay, and single-question checkpoints.
- **Multi-Question Quizzes & Results:** 5-question A–D quizzes linked to lessons, progressive stepper UI, pass/fail scoring, one-time bonus XP on first pass, mistake review with explanations, and correct-answer recaps (`/quizzes/`).
- **Grammar Exercises:** Interactive Cebuano pattern exercises (`Complete the phrase`, `Translate to Cebuano`, `Word order`, `Choose the particle`) with category/type filters and instant AJAX feedback (`/grammar/`).
- **Phrasebook & Phrase Requests:** Searchable, category-filtered phrasebook with pagination, native-speaker audio playback, and learner phrase-request submissions (`/phrasebook/`).
- **Learner Feedback:** Submission form by topic and personal feedback history (`/feedback/`).
- **Learner Dashboard:** Daily goal progress bar, streak & XP counters, Bito encouragement card, recent activity feed, and unlocked milestone badges.
- **Administrator Workspace:** Unified sidebar shell with overview metrics, topic completion bars, attention queue, workspace activity, full CRUD for Lessons (with inline phrases), Phrases & Phrase Categories, Quizzes (with inline A–D questions), Grammar Exercises, Learner Accounts, Phrase Request & Feedback Review queues, and Reports + CSV Export (`/dashboard/admin/reports/`).
- **Hardening & Production Security:** Server-side validation, PostgreSQL `CHECK` and case-insensitive `UNIQUE` constraints, custom `403`/`404`/`500` error pages, `DEBUG=False`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, WhiteNoise static serving, and Gunicorn.

### Future Work (Not Built in This Release)

- Grammar completion certificates (`certificates`)
- Numeric 1–5 star ratings on lessons
- Dedicated database-backed `achievements` / `user_achievements` tables (currently computed dynamically from learner progress)
- Studio native-speaker audio recordings uploaded for seeded lessons (browser speech preview is currently used until studio recordings are uploaded via the admin portal)

## Technology

- Python 3.10+
- Django 5.2
- PostgreSQL (Supabase hosted PostgreSQL in production), with automatic local SQLite (`db.sqlite3`) backup fallback when `DATABASE_URL` is omitted or PostgreSQL is unreachable
- WhiteNoise + Gunicorn on Render
- Supabase Storage (`lesson-audio` bucket) for uploaded audio files

PostgreSQL is the primary database and is strictly enforced in production (`DEBUG=False`). In local development (`DEBUG=True`) or when `DB_SQLITE_FALLBACK=True`, the application automatically falls back to `db.sqlite3` if `DATABASE_URL` is omitted or PostgreSQL is unreachable.

## Run Locally

### Windows PowerShell

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` with a local `SECRET_KEY`, `DEBUG=True`, `ALLOWED_HOSTS=127.0.0.1,localhost`, and your local PostgreSQL `DATABASE_URL`:

```dotenv
SECRET_KEY=your-long-random-secret
DEBUG=True
ALLOWED_HOSTS=127.0.0.1,localhost
DATABASE_URL=postgresql://postgres:your-password@localhost:5432/bisdak_basics
```

Create the `bisdak_basics` database, then run:

```powershell
python manage.py migrate
python manage.py runserver
```

### Running Automated Tests

Ensure `.env` points `DATABASE_URL` to a PostgreSQL user with `CREATEDB` permission, activate `.venv`, and run:

```powershell
python manage.py test core accounts
```

The test suite (`core/tests.py`) runs **64 automated tests** covering:
- Production settings & security headers (`CSRF_TRUSTED_ORIGINS`, `SECURE_HSTS_SECONDS`, `SECURE_CONTENT_TYPE_NOSNIFF`, `X_FRAME_OPTIONS`, `SESSION_COOKIE_HTTPONLY`).
- Server-side validation, PostgreSQL constraints, atomic transactions, and delete confirmations.
- Role-based access control (learner vs. administrator isolation, cross-user 404s, POST-only mutations, custom 403/404/500 pages).
- Full learner & admin flows (registration, login, sequential learning path, quizzes & results, grammar exercises, phrasebook & requests, feedback queue, learner management, reports & CSV export, and query-count limits).

## Deployment Steps Followed (Render + Supabase)

1. **Provisioned Hosted PostgreSQL on Supabase:** Created a Supabase project, copied the **Session Pooler** PostgreSQL connection URI (`:5432`), and created a public `lesson-audio` Storage bucket (15 MB limit, audio MIME types) for uploaded native-speaker audio.
2. **Configured Render Web Service:** Connected the public GitHub repository (`Zephyrdoestech/BisdakBasics-Eral-Darryll-G01`) to Render deploying from the `main` branch with:
   - **Build Command:** `bash build.sh` (runs `pip install -r requirements.txt`, `python manage.py collectstatic --no-input`, `python manage.py migrate`, and `python manage.py seed_demo_data`)
   - **Start Command:** `python -m gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --log-file -`
3. **Set Environment Variables on Render (never committed to Git):**
   - `SECRET_KEY` (generated random production secret)
   - `DEBUG=False`
   - `DATABASE_URL` (Supabase Session Pooler PostgreSQL URI)
   - `ALLOWED_HOSTS=bisdak-basics.onrender.com` (also auto-populated via `RENDER_EXTERNAL_HOSTNAME`)
   - `CSRF_TRUSTED_ORIGINS=https://bisdak-basics.onrender.com` (also auto-populated via `RENDER_EXTERNAL_HOSTNAME` / `RENDER_EXTERNAL_URL`)
   - `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_STORAGE_BUCKET=lesson-audio`
4. **Verified Seed Data & Test Accounts:** Confirmed migrations `0001`–`0010` and `seed_demo_data` applied (seeding 4 lessons, 20 lesson phrases, 4 phrasebook categories, 20+ phrasebook entries, 6 five-question quizzes / 30 questions, 10 beginner grammar exercises, presentation learner activity, and sample moderation queues) and provisioned `learner.test`, `admin.test`, and 3 demo learner accounts.
5. **Verified Live HTTPS Site:** Tested `https://bisdak-basics.onrender.com/` over HTTPS, verified static CSS/JS/SVG assets via WhiteNoise, verified custom 404 rendering on invalid URLs, and verified both learner and administrator portals.

## Repository Safety

Keep `.env`, virtual environments (`.venv/` or `venv/`), `staticfiles/`, and `__pycache__/` out of commits.
