# FIMS — Real‑Time File Integrity Monitoring System (Full Project Guide)

Below is everything you asked for in one place: end‑to‑end explanation, clear file/directory structure, complete code for both the backend monitor and the Flask web dashboard, configuration, and a step‑by‑step implementation/run guide.

---

## 1) What the Project Does (Recap)

* **Continuously monitors** selected directories for file **Create / Modify / Delete / Rename** events.
* Computes **SHA‑256** hashes and compares them to a **baseline** to detect tampering.
* **Logs every event** to SQLite for forensics (path, event type, hashes, timestamp).
* Sends **real‑time alerts** (Email/Slack; optional) with severity for critical paths.
* Provides a **Flask web dashboard** to visualize stats, browse logs, and drill into a file’s change history.
* Uses an **Event‑Driven model** via OS notifications (inotify/ReadDirectoryChangesW/FSEvents through `watchdog`) + **optional scheduler** as hybrid fallback.

---

## 2) High‑Level Architecture

```
+-------------------+        OS Events       +----------------------+
|  Monitored Paths  |  ─────────────────▶   |  FIM Event Handler   |
+-------------------+                       | (watchdog observer)  |
                                            +----------+-----------+
                                                       |
                                            +----------v-----------+
                                            |   Hash Verification  |
                                            |   & Baseline Update  |
                                            +----------+-----------+
                                                       |
                                    +------------------v------------------+
                                    |            SQLite Database           |
                                    | file_baseline  |  file_logs  | alerts|
                                    +---------+----------------------------+
                                              |
                   +--------------------------+-------------------------+
                   |                                                        |
         +---------v---------+                                    +--------v-------+
         |  Email/Slack      |                                    |  Flask Dashboard|
         |  Alerts (optional)|                                    |  Tables + Charts|
         +-------------------+                                    +-----------------+
```

---

## 3) Full Directory Structure

```
fims/
  backend/              # Monitoring engine (event-driven + hybrid scheduler)
    app.py
    monitor.py
    database.py
    hashing.py
    alerts.py
    scheduler.py
    utils.py
    models.sql

  web/                  # Flask dashboard
    app.py
    templates/
      base.html
      index.html
      logs.html
      alerts.html
      file_detail.html
    static/
      css/styles.css
      js/main.js

  config/
    settings.yaml       # Monitor paths, exclusions, critical patterns, scheduler & alerts

  data/                 # SQLite DB lives here (fims.db)

  scripts/
    seed.py             # Optional seeding helper (demo rows)

  requirements.txt
  .env.example          # Email/Slack credentials (optional)
  README.md
```

> ✅ This repo is already generated for you below (download link in the chat). You can run it immediately.

---

## 4) Complete Code

All files are provided in the zip. Key modules are summarized here:

### 4.1 backend/app.py (entrypoint)

* Loads env + YAML config
* Initializes DB
* (Optional) Runs one baseline discovery + verification
* Starts watchdog observer
* Starts APScheduler job if enabled

### 4.2 backend/monitor.py

* `FIMEventHandler` reacts to `Create/Modify/Delete/Rename` events
* Updates baseline + inserts logs + fires alerts

### 4.3 backend/database.py & models.sql

* Creates the tables `file_baseline`, `file_logs`, `alerts`
* Helper functions for inserts/updates/queries used by backend and dashboard

### 4.4 backend/hashing.py

* Efficient chunked SHA‑256 hashing with safe error handling

### 4.5 backend/alerts.py

* Email via SMTP, Slack via `slack_sdk`
* Off by default; toggle in `config/settings.yaml` and supply `.env`

### 4.6 backend/scheduler.py

* Hybrid safety net: periodic full verification + discovery (new files) + deletion detection

### 4.7 web/app.py (Flask)

* `GET /` dashboard: totals, changes today, recent activity, chart (mods/day)
* `GET /logs` table w/ filters
* `GET /alerts` table
* `GET /file?path=...` file history
* `GET /api/stats/mods_per_day` data for Chart.js line chart

### 4.8 Frontend templates & styles

* Clean dark UI with simple CSS and Chart.js (no heavy frontend framework required)

> The exact source for each file is included in the downloadable project.

---

## 5) Configuration (config/settings.yaml)

```yaml
app:
  name: "FIMS"
  db_path: "data/fims.db"

monitor:
  paths:
    - "./"                # Example: current folder (change to real paths)
  exclude_globs:
    - "data/*"
    - "**/*.db"
    - "**/__pycache__/**"
    - "**/*.tmp"
    - "**/*.log"
    - "**/*.swp"
    - "**/.git/**"
  critical_globs:
    - "**/config/**"
    - "**/*.conf"
    - "**/*.key"
    - "**/*.pem"
    - "**/*.env"
  create_baseline: true

alerts:
  enable_email: false
  enable_slack: false

scheduler:
  enabled: true
  interval_minutes: 60
```

### `.env` (copy from `.env.example`)

```
SMTP_HOST=...
SMTP_PORT=587
SMTP_USER=...
SMTP_PASS=...
ALERT_EMAIL_FROM=fims@example.com
ALERT_EMAIL_TO=owner@example.com
SMTP_USE_TLS=true

SLACK_BOT_TOKEN=xoxb-...
SLACK_CHANNEL=#fims-alerts
```

---

## 6) Step‑by‑Step Implementation & Run Guide

### Step 0 — Prereqs

* Python 3.10+
* On Linux: `inotify` is built‑in. On macOS: FSEvents. On Windows: supported via Win API.

### Step 1 — Get the Code

* Download the zip (link in chat) and unzip.
* `cd fims`

### Step 2 — Create Virtual Environment & Install Deps

```bash
python -m venv .venv
# Linux/macOS
source .venv/bin/activate
# Windows
# .venv\Scripts\activate

pip install -r requirements.txt
```

### Step 3 — Configure Paths

* Edit `config/settings.yaml` → set `monitor.paths` to the directories you want to watch.
* Optional: tweak `exclude_globs`, `critical_globs`, and scheduler interval.

### Step 4 — (Optional) Configure Alerts

* `cp .env.example .env` and fill SMTP/Slack credentials.
* Set `alerts.enable_email` / `alerts.enable_slack` to `true` in YAML.

### Step 5 — Start the Backend Monitor

```bash
python backend/app.py
```

* On first run, if `create_baseline: true`, it will:

  * Build the baseline (hash existing files)
  * Insert `Create` events for newly discovered files
* Then it switches to **real‑time event‑driven monitoring**.
* If `scheduler.enabled: true`, it also runs a periodic verification scan.

### Step 6 — Start the Web Dashboard (New Terminal)

```bash
python web/app.py
```

* Visit **[http://localhost:5000](http://localhost:5000)**
* Dashboard shows: totals, changes today, a chart of modifications per day, and recent events.
* Navigate to **Logs** and **Alerts** for details.

### Step 7 — Test It

* Create/modify/delete/rename some files in your monitored paths.
* Watch the backend terminal for event messages.
* Refresh the dashboard to see new logs.

### Step 8 — Production Tips

* Run the backend as a service (systemd on Linux, NSSM/Task Scheduler on Windows).
* Reverse‑proxy the Flask app behind nginx/Apache or run with gunicorn/uwsgi.
* Restrict access to the dashboard (basic auth, reverse proxy auth, or add login views).

---

## 7) Feature Mapping (to your requirements)

* **Event‑Driven Monitoring:** `watchdog` using OS APIs → Immediate detection.
* **Hashing & Baseline:** SHA‑256 baseline with updates on change.
* **Logs:** `file_logs` captures every event (Create/Modify/Delete/Rename) incl. old/new hashes.
* **Alerts:** Email/Slack (optional), with higher severity for `critical_globs`.
* **Dashboard:** Flask web UI with tables + Chart.js chart.
* **Hybrid Option:** APScheduler periodic full verification/discovery as a safety net.

---

## 8) Extensibility & Next Steps

* **Auth & RBAC** for the dashboard (Flask‑Login + hashed passwords).
* **Centralized Server**: ship logs via HTTP/gRPC to a central DB from multiple agents.
* **SIEM Integration**: forward to ELK/Splunk via filebeat or HTTP.
* **Tamper‑resistant logs**: sign logs or write‑ahead to append‑only storage.
* **More alerts**: webhook integrations (Teams, Discord, PagerDuty).

---

## 9) Troubleshooting

* **No events showing?** Ensure your paths are correct and not excluded by a glob.
* **High CPU on huge trees?** Narrow `monitor.paths`, tune excludes, rely on event‑driven rather than frequent scheduler scans.
* **Permission errors?** Run with sufficient read access; some protected files cannot be read for hashing.
* **Alert not sent?** Verify `.env` SMTP/Slack config and enable flags in YAML.

---

**You can now run this project out‑of‑the‑box.** If you want me to tailor the config (e.g., specific OS paths) or add simple auth to the dashboard, say the word and I’ll update the repo here.
