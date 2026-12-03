# BionixReader

A bionic-reading document reader built with Django and Supabase (PostgreSQL + Storage).
Upload a document, read it with bolded word beginnings, and track your speed, streaks and daily goal.

## Features
- Register / log in / log out, **password change**, **forgot-password reset by email**
- **Settings page**: edit email, reader theme / font size / bold intensity / daily goal, delete account
- Upload **.txt, .md, .pdf, .docx and .epub** (up to 5 MB; PDFs need selectable text)
- Bionic reader with resume-where-you-left-off and per-session speed tracking
- Dashboard with stats cards, **charts** (words per day, speed over time), daily goal, search / sort, **rename** and remove
- History page (JOIN demo: `dashboard/views.py::history`) and Unread page (SUBQUERY demo: `unread_documents`)

## Setup
```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then fill it in (see below)
python manage.py migrate
python manage.py createsuperuser   # optional, for /admin
python manage.py runserver
```
Open http://127.0.0.1:8000/. With no `.env` the app falls back to a local SQLite database
and local `media/` storage, so you can try it without Supabase.

### Database (Supabase PostgreSQL)
Fill `DB_*` in `.env` with the **Session pooler** details from Supabase -> Project Settings -> Database.
Free projects pause after about a week of inactivity; resume it from the dashboard if you see
"tenant/user not found".

### File storage (Supabase Storage)
By default uploads go to the local `media/` folder. To store them in the cloud instead:
1. Supabase -> Storage -> **New bucket** named `documents`, keep it **private**.
2. Project Settings -> API: copy the **Project URL** and the **service_role** key into
   `SUPABASE_URL` and `SUPABASE_SERVICE_KEY` in `.env`. Never expose the service key in the browser or commit it.
3. Move files you already uploaded locally: `python manage.py upload_local_media`.

### Email (password reset)
With `EMAIL_HOST` blank, reset emails are printed in the terminal running `runserver`.
For real email set `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` (Gmail needs an App Password).

## Tests
Run against SQLite so the tests never touch Supabase:
```bash
mv .env .env.bak && python manage.py test && mv .env.bak .env
```

## Demo data
`python manage.py seed_sample_data` creates user `testy` with sample documents and reading sessions.

## Deploying
Set these in the host's environment (not in Git):
`DJANGO_DEBUG=False`, `DJANGO_SECRET_KEY=<random>`, `DJANGO_ALLOWED_HOSTS=your.domain`,
`DJANGO_CSRF_TRUSTED_ORIGINS=https://your.domain`, then run `python manage.py collectstatic`
and serve with gunicorn behind HTTPS. With `DJANGO_DEBUG=False` the app refuses to start without a secret key,
and enables secure cookies, HTTPS redirect and HSTS.

## Project layout
- `accounts/` - auth, profile/stats models, settings page, password change/reset
- `dashboard/` - documents, reader, history, charts; `extractors.py` (PDF/DOCX/EPUB text), `storage.py` (Supabase Storage)
- `templates/`, `static/` - UI
