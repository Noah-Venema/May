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

Open http://127.0.0.1:5000

## Workflow

- `main` is always stable.
- New pages/features are built on `feature/<name>` branches and merged via PR.
