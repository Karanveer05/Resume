# Resume Builder — DevOps Project

A web app that **asks you simple questions, then builds a professional resume** in one of
**5 templates** and gives it to you as a **PDF**. Anyone can use it without an account;
logging in saves resumes so they can be edited later.

The app is delivered with a full **DevOps pipeline**: every `git push` is tested, packaged
into a Docker image, smoke-tested with PostgreSQL in Docker Compose, published to Docker Hub
and deployed to Render automatically.

![Home page](docs/screenshots/home.png)

---

## 1. Architecture

```mermaid
flowchart LR
    dev[Developer] -->|git push| gh[GitHub repo]
    gh --> ci

    subgraph ci[GitHub Actions CI/CD]
        t[1. Test<br/>pytest - 20 tests] --> b[2. Build Docker image<br/>+ smoke test with Compose]
        b --> p[Push image<br/>to Docker Hub]
        p --> d[3. Deploy<br/>Render deploy hook]
    end

    p --> hub[(Docker Hub<br/>resume-builder:sha)]
    d --> render
    hub -->|pull image| render

    subgraph render[Render cloud]
        web[Web service<br/>Gunicorn + Flask] --> db[(PostgreSQL)]
    end

    user[User's browser] -->|HTTPS| web
```

| Layer | Tool |
|---|---|
| Application | Python 3.11, Flask, Flask-Login, SQLAlchemy |
| PDF engine | WeasyPrint (HTML/CSS → PDF) |
| Database | PostgreSQL 16 (SQLite for local dev/tests) |
| App server | Gunicorn |
| Container | Docker (non-root user, health check) |
| Local stack | Docker Compose (app + Postgres) |
| CI/CD | GitHub Actions |
| Registry | Docker Hub |
| Hosting | Render (free web service + free Postgres), defined in `render.yaml` |
| Monitoring | `/healthz` endpoint used by Docker, Render and the pipeline |

---

## 2. Features

- Landing page with live template previews
- **Question wizard** — 8 steps: Personal details → Summary → Education → Experience → Projects → Skills & languages → Certificates → Choose template
- Add as many education / job / project / certificate entries as needed
- Optional photo upload (JPG/PNG/WebP, validated)
- **Live preview** next to the form
- **5 templates**: Classic, Modern, Minimal, Professional, Creative — switch any time
- **PDF download** in one click (multi-page resumes paginate correctly)
- **No login needed**; sign up to save — resumes built as a guest move into the new account
- Dashboard: edit, download, delete saved resumes
- Security: hashed passwords, CSRF protection on every form, users can only open their own resumes, no open redirects

---

## 3. Project structure

```
├── app/
│   ├── __init__.py          # app factory, DB, CSRF
│   ├── models.py            # User, Resume tables
│   ├── resume_data.py       # wizard steps, templates, form parsing
│   ├── builder.py           # wizard, preview, PDF routes
│   ├── auth.py              # sign up / log in / log out
│   ├── main.py              # home, dashboard, /healthz
│   ├── pdf.py               # HTML → PDF with WeasyPrint
│   ├── templates/           # pages + resumes/ (the 5 resume templates)
│   └── static/              # CSS, JS, images
├── tests/                   # pytest test suite
├── Dockerfile
├── docker-compose.yml
├── render.yaml              # Render infrastructure as code
├── .github/workflows/ci-cd.yml
└── requirements.txt
```

---

## 4. Run it

### With Docker (recommended)

```bash
docker compose up --build
```

Open <http://localhost:8000>. This starts two containers: `web` (the app) and `db` (PostgreSQL).
Check health: <http://localhost:8000/healthz>

### Without Docker (development)

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows   (Linux/Mac: source .venv/bin/activate)
pip install -r requirements-dev.txt
flask --app wsgi run
```

Uses a local SQLite file. On Windows the WeasyPrint library can't load its Linux libraries,
so put the standalone `weasyprint.exe` (from the WeasyPrint GitHub releases) in `.tools/`
or set `WEASYPRINT_EXE` — PDFs then work locally too.

### Tests

```bash
pytest -v
```

---

## 5. CI/CD pipeline (`.github/workflows/ci-cd.yml`)

| Job | What it does | Runs on |
|---|---|---|
| **1. Test** | Installs Python + Pango, runs all `pytest` tests (wizard, login, security, PDF) | every push & PR |
| **2. Build** | Builds the Docker image, starts it with Postgres using Docker Compose, smoke-tests `/healthz`, the home page and a PDF from every template | every push & PR |
| | Pushes the image to Docker Hub as `:<commit>` and `:latest` | push to `main` |
| **3. Deploy** | Calls the Render deploy hook with the exact image just tested, then waits until the live `/healthz` reports the new commit | push to `main` |

If any step fails, the next ones don't run — broken code never reaches production.

### One-time setup

1. **GitHub** — create a repo and push this code to the `main` branch.
2. **Docker Hub** — create an account → *Account settings → Personal access tokens* → create a token (Read & Write).
3. **GitHub secrets** — repo → *Settings → Secrets and variables → Actions*:
   - `DOCKERHUB_USERNAME` — your Docker Hub username
   - `DOCKERHUB_TOKEN` — the token from step 2
4. Push once so the pipeline publishes the first image to Docker Hub.
5. **Render** — put your Docker Hub username in `render.yaml`, push, then in Render: *New → Blueprint* → pick the repo. Render creates the web service and the Postgres database.
6. Render → web service → *Settings → Deploy Hook* → copy the URL. Add it as GitHub secret `RENDER_DEPLOY_HOOK_URL`.
7. Add a GitHub **variable** (not secret) `RENDER_APP_URL` = your app URL, e.g. `https://resume-builder-xxxx.onrender.com`.

From now on every push to `main` goes live automatically.

> Render free plan notes: the web service sleeps after ~15 min idle (first request takes ~1 min),
> and the free Postgres database expires after 30 days — enough for the course demo.

---

## 6. Health check

`GET /healthz`

```json
{"status": "ok", "database": "ok", "pdf_engine": "weasyprint", "version": "a1b2c3d"}
```

Used by the Docker `HEALTHCHECK`, by Docker Compose (`--wait`), by Render (`healthCheckPath`)
and by the pipeline to confirm the new version is live.

---

## 7. Screenshots for the submission

| Screenshot | Where |
|---|---|
| Home page | `docs/screenshots/home.png` |
| Question wizard | `docs/screenshots/wizard.png` |
| Template picker + preview | `docs/screenshots/choose-template.png` |
| Dashboard | `docs/screenshots/dashboard.png` |
| Downloaded PDF | `docs/screenshots/sample-resume.pdf` |
| GitHub Actions run (all 3 jobs green) | take after first push |
| Docker Hub image tags | take after first push |
| Render dashboard + live URL | take after first deploy |
| `docker compose ps` showing both containers healthy | take locally |
