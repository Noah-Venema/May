# May Crew Contracting — Website

Marketing/website for May Crew Contracting (Allendale, MI). Home construction,
repairs, drywall, painting, and handyman services.

## Stack
- Flask (backend)
- Bootstrap 5 (styling)
- Stripe (payments — coming soon)

## Setup

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
python app.py
```

Open http://127.0.0.1:5001

## Workflow

- `main` is always stable.
- New pages/features are built on `feature/<name>` branches and merged via PR.

## Admin page

Visit http://127.0.0.1:5001/admin to edit business info, About page text, and
payment information. The first time, you'll be asked to create a password
(only possible from the same computer). To set/reset it from a terminal:

```bash
flask --app app set-admin-password
```

Edits are saved in `instance/site.db` (not committed). Before hosting behind a
proxy, set the admin password with the command above and set `SECRET_KEY`.
