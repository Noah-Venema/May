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

## Hosting on PythonAnywhere (free)

1. Sign up at pythonanywhere.com (free "Beginner" account). Your site will be
   `https://YOURUSERNAME.pythonanywhere.com`.
2. **Consoles** tab -> start a **Bash** console, then:
   ```bash
   git clone https://github.com/Noah-Venema/May.git
   cd May
   python3 -m venv venv && source venv/bin/activate
   pip install -r requirements.txt
   flask --app app set-admin-password
   ```
   (The repo must be public, or clone with a GitHub token.)
3. **Web** tab -> **Add a new web app** -> **Manual configuration** -> pick the
   same Python version you used in the console.
4. On the Web tab set **Virtualenv** to `/home/YOURUSERNAME/May/venv`.
5. Open the **WSGI configuration file** link, delete its contents, and paste in
   `deploy/pythonanywhere_wsgi.py` (replace `YOURUSERNAME`).
6. Under **Static files** add URL `/static/` -> directory
   `/home/YOURUSERNAME/May/static`.
7. Click **Reload**. Visit `/admin/login` and sign in with the password from
   step 2. First-time setup in the browser is intentionally disabled online.

To update later: `cd May && git pull`, then **Reload** on the Web tab. Admin
edits (`instance/site.db`) and uploaded photos are kept across updates. Free
accounts must click "Run until 3 months from today" on the Web tab to keep the
site up.
