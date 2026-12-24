<div align="center">

# Multi-System Integration Dashboard

**A full-stack data-integration app that extracts records from an external REST API and CSV files, transforms them, loads them into SQLite, and serves a unified, source-tagged view in a React dashboard.**

<br />

![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-D71F00?style=for-the-badge&logo=sqlalchemy&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?style=for-the-badge&logo=sqlite&logoColor=white)
![React](https://img.shields.io/badge/React_19-20232A?style=for-the-badge&logo=react&logoColor=61DAFB)
![Vite](https://img.shields.io/badge/Vite-646CFF?style=for-the-badge&logo=vite&logoColor=white)
![Axios](https://img.shields.io/badge/Axios-5A29E4?style=for-the-badge&logo=axios&logoColor=white)
![JavaScript](https://img.shields.io/badge/JavaScript-F7DF1E?style=for-the-badge&logo=javascript&logoColor=black)

[Overview](#overview) •
[Features](#features) •
[Architecture](#architecture) •
[Getting Started](#getting-started) •
[API Reference](#api-reference) •
[Project Structure](#project-structure) •
[Roadmap](#roadmap)

</div>

---

## Overview

Organisations often hold the same entities in several systems: a third-party API, an internal database, and ad-hoc spreadsheets. This project models that problem end to end. A **FastAPI integration layer** pulls user records from an external REST API ([JSONPlaceholder](https://jsonplaceholder.typicode.com/users)) and from uploaded CSV files. It enriches each record and upserts it into a local **SQLite** database. Then it merges the live API data with the stored data into a single dataset. Every record is tagged **`API`**, **`Database`** or **`Both`**, so the dashboard shows exactly where each one comes from.

It mirrors the extract → transform → load → reconcile pattern used by enterprise integration platforms such as Oracle Integration Cloud (OIC), on a small, readable scale.

## Features

- **REST API extraction with retries**: fetches users from the external API with a 10-second timeout and up to 3 attempts using exponential backoff (1s, 2s). If the API is still unreachable, it returns a clean `502`.
- **Transformation step**: normalises each record (`id`, `name`, `email`) and derives a new `domain` field from the email address after validation.
- **Idempotent upsert into SQLite**: inserts new records and updates existing ones by ID inside a single transaction, rolling back if anything fails. Returns inserted and updated counts.
- **CSV ingestion**: upload a `.csv` file with `id`, `name` and `email` columns. An invalid record rejects the entire file with a validation message. Valid rows go through the same transform-and-upsert pipeline. A sample file, [`example.csv`](./example.csv), is included.
- **Multi-source merge and source tagging**: combines the database and live API datasets by ID, prefers the stored database values, and tags each record `API`, `Database` or `Both`.
- **Manual sync trigger**: a **Sync data** button runs the API → transform → database pipeline on demand.
- **Built-in log viewer**: an in-memory log handler keeps the 50 most recent backend log entries, available at `/logs` and in a **System logs** modal in the UI.
- **Dashboard UX**: a responsive user directory with source counts, search, sorting, pagination, CSV previews, filtered exports and the last successful sync time.
- **Interactive API docs**: FastAPI's auto-generated Swagger UI at `/docs`.

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | React 19, Vite |
| HTTP client | Axios |
| Backend / integration layer | FastAPI, Uvicorn |
| ORM & database | SQLAlchemy, SQLite (`integration_dashboard.db`) |
| External data source | JSONPlaceholder REST API (fetched with `requests`) |
| File ingestion | `python-multipart` + Python `csv` module |
| Tooling | ESLint |

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        API[(External REST API<br/>JSONPlaceholder)]
        CSV[/CSV upload/]
    end

    subgraph Backend["FastAPI integration layer"]
        EX[Extract<br/>fetch with retry + backoff]
        TR[Transform<br/>normalise + derive domain]
        LD[Load<br/>upsert by ID]
        MG[Merge & tag<br/>API / Database / Both]
        LOG[In-memory logs]
    end

    DB[(SQLite)]
    UI[React dashboard]

    API --> EX --> TR
    CSV --> TR
    TR --> LD --> DB
    DB --> MG
    API --> MG
    MG -->|/get-merged-data| UI
    UI -->|/sync-data · /upload-csv| Backend
    LOG -->|/logs| UI
```

### Data flow

1. The user clicks **Sync data** (or **Upload CSV**) in the dashboard.
2. The backend extracts records from the external API (with retries) or parses the uploaded CSV.
3. Each record is **transformed**, for example the email domain is extracted:

   ```json
   // input
   { "id": 1, "name": "Leanne Graham", "email": "Sincere@april.biz" }

   // output
   { "id": 1, "name": "Leanne Graham", "email": "Sincere@april.biz", "domain": "april.biz" }
   ```

4. Records are **upserted** into SQLite, and the response reports how many were inserted and updated.
5. The dashboard reloads `/get-merged-data`, which reads every database record and fetches the live API data again.
6. Both datasets are **merged by ID** and tagged:
   - `Both`: present in the database and the API (for example, synced API users)
   - `Database`: only in the database (for example, rows loaded from CSV)
   - `API`: only in the live API (not synced yet)
7. The unified dataset, sorted by ID, is shown in the table.

## Getting Started

### Prerequisites

- Python 3 with `pip`
- Node.js and npm (a version supported by Vite 8)
- Internet access (the backend calls `jsonplaceholder.typicode.com`)

### 1. Clone the repository

```bash
git clone https://github.com/ghanshyamhadiya/multi-system-integration-dashboard.git
cd multi-system-integration-dashboard
```

### 2. Run the backend

```bash
cd backend
python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # macOS / Linux
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

- API: `http://localhost:8000`
- Swagger docs: `http://localhost:8000/docs`

Startup creates missing SQLite tables (`users`, `import_sources` and `sync_state`) in `integration_dashboard.db`. Back up existing databases before upgrading.

> The frontend defaults to `http://localhost:8000`. Set `VITE_API_URL` before starting or building Vite to change it. The backend accepts browser origins on localhost and 127.0.0.1 at ports 5173 and 4173. Override with a comma-separated `ALLOWED_ORIGINS` environment variable. Keep the app local until authentication is added.

### 3. Run the frontend

In a second terminal, from the repository root:

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

### 4. Try it

1. Click **Sync data**. API users are loaded into SQLite and appear tagged `Both`.
2. Click **Upload CSV** and pick [`example.csv`](./example.csv). Review the proposed counts and first five records, then choose **Import CSV**. Its rows (IDs 101–103) appear tagged `Database`.
3. Click **System logs** to inspect the retry, transform and upsert activity.

### Using the directory

- Select a summary card or use the source menu to filter users. Counts cover the whole directory. **Both sources** means the same ID appears in the live and saved datasets. During an outage the dashboard shows saved users and marks live counts unavailable.
- Search by name, ID, email or domain. Select a column heading to toggle sort order. On small screens, use the sort menu and direction button. Choose 10, 25, 50 or 100 rows per page.
- **Export CSV** downloads all matching rows in the current order across all pages. The file includes the domain and source. Values that could be interpreted as spreadsheet formulas receive a leading apostrophe.
- Preview checks the entire CSV against saved records without committing. Cancel leaves the database unchanged. Import checks again in case another user changed the data.
- The last sync time comes from SQLite and displays in local time. Only successful API syncs since this upgrade set it. Uploads and refreshes leave it unchanged.

### Frontend scripts

| Command | Description |
|---|---|
| `npm run dev` | Start the Vite dev server |
| `npm run build` | Production build |
| `npm run preview` | Preview the production build |
| `npm run lint` | Run ESLint |

### Import rules

- Upload a UTF-8 CSV of up to 5 MiB. A BOM is optional. Include unique headers, a positive ID up to 9007199254740991, a nonblank name and a conventional email address. Email comparisons ignore case.
- Each import commits as a unit. Invalid CSV data or repeated IDs or emails within a file return HTTP 422. An email already assigned to another ID or an attempt to change another source's record returns HTTP 409. Correct the reported record and retry the whole batch.
- IDs are shared across sources. Only the source that inserted a record can update it. Existing rows without ownership metadata stay protected. An identical name and email from a different or unknown source counts as unchanged. For conflicting legacy rows, review ownership before assigning a source in `import_sources` (`user_id`, `source` of `CSV` or `API`).
- The merged view uses saved values for overlapping IDs and warns about differences. When the live feed fails or returns invalid data, the view returns saved rows with a warning. Sync and direct fetch return HTTP 502 in that case.
- If your network requires a custom trusted CA, configure `REQUESTS_CA_BUNDLE` with your approved PEM bundle.

### Tests

From `backend`, install the normal dependencies plus `python -m pip install httpx`, then run `python -m unittest -v`. Tests use in-memory SQLite and mock the upstream HTTP call. From `frontend`, run `npm ci`, `node --test src/directory.test.js`, `npm run lint` and `npm run build`.

## API Reference

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/fetch-api-data` | Fetch raw user data from the external REST API (with retry) |
| `POST` | `/sync-data` | Extract from the API, transform, and upsert into SQLite. Returns inserted/updated counts |
| `POST` | `/preview-csv` | Validate a CSV upload and return the first five rows with proposed counts without saving |
| `POST` | `/upload-csv` | Upload a `.csv` file (`multipart/form-data`, field `file`) with `id,name,email` columns. Returns `records_inserted` and `records_updated` |
| `GET` | `/get-merged-data` | Merged API + database dataset, each record tagged `API`, `Database` or `Both` |
| `GET` | `/logs` | The 50 most recent backend log entries, newest first |

Example `/get-merged-data` response:

```json
{
  "api_available": true,
  "last_sync": "2026-01-20T08:15:00+00:00",
  "warning": null,
  "data": [
    { "id": 1, "name": "Leanne Graham", "email": "Sincere@april.biz", "domain": "april.biz", "source": "Both" },
    { "id": 101, "name": "Alice Smith", "email": "alice@corporate.com", "domain": "corporate.com", "source": "Database" }
  ]
}
```

## Project Structure

```
multi-system-integration-dashboard/
├── backend/
│   ├── main.py            # FastAPI app, CORS, endpoints and merge/tagging logic
│   ├── services.py        # API fetch with retry, transformation, upsert, CSV parsing
│   ├── models.py          # SQLAlchemy User model (users table)
│   ├── database.py        # SQLite engine, session factory, get_db dependency
│   ├── logger.py          # Console + in-memory log handler (last 50 entries)
│   └── requirements.txt   # Python dependencies
├── frontend/
│   ├── src/
│   │   ├── App.jsx        # Dashboard: table, sync, CSV upload, logs modal
│   │   ├── Directory.jsx  # Source cards, search, table and pagination
│   │   ├── directory.js   # Filtering, ordering and CSV generation
│   │   ├── main.jsx       # React entry point
│   │   ├── App.css        # Component styles
│   │   └── index.css      # Global styles
│   ├── index.html
│   ├── vite.config.js
│   └── package.json
├── example.csv            # Sample CSV for the upload feature
└── README.md
```

## Roadmap

- [ ] Authentication and role-based access
- [ ] Scheduled sync jobs (cron-based automation)
- [ ] Additional external systems as data sources
- [ ] Cloud deployment (AWS / GCP / Azure)
- [ ] Monitoring and alerting

---

<div align="center">

### Author

**Ghanshyam Hadiya**

[![LinkedIn](https://img.shields.io/badge/LinkedIn-0A66C2?style=for-the-badge)](https://www.linkedin.com/in/ghanshyam-hadiya-13971b2bb/)
[![GitHub](https://img.shields.io/badge/GitHub-181717?style=for-the-badge&logo=github&logoColor=white)](https://github.com/ghanshyamhadiya)
[![Portfolio](https://img.shields.io/badge/Portfolio-000000?style=for-the-badge&logo=vercel&logoColor=white)](https://ghanshyamhadiya.vercel.app/)

</div>
