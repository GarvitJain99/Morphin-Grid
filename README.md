# ⚡ Morphin Grid Telemetry Pipeline

An agentic, real-time telemetry processing pipeline designed to ingest Ranger suit telemetry, filter duplicate readings, sanitize corrupted sensor packets ("virus infection"), run offline/online ML activity classification using a Random Forest classifier (UCI HAR approach), and alert command centers of emergency situations (Ranger Down).

---

## 🚀 How to Start the Project

You can run this pipeline in two ways: using **Docker Compose** (recommended, zero database setup) or running the processes **locally** on your host machine.

---

### Option A: Starting via Docker Compose (Recommended)

This compiles and boots the entire stack—PostgreSQL, Redis, FastAPI, Celery, and Streamlit—inside isolated containers. 

#### 1. Start the Containers
Make sure **Docker Desktop** is open and running, then execute:
```bash
docker compose up --build -d
```
*This starts:*
* **PostgreSQL** mapped to host port `5433` (to avoid collision with host local Postgres).
* **Redis** mapped to host port `6380` (to avoid collision with host local Redis).
* **FastAPI API** on port `8000`.
* **Celery Background Worker**.
* **Streamlit Dashboard** on port `8501`.

#### 2. Seed the Database (Automatic)
The FastAPI API container now automatically creates the tables and seeds the baseline Ranger and Zord references on startup. **No manual seeding is required!**

*(Optional)* If you wish to manually re-seed or check the database seeding at any point, you can run:
* **Windows (PowerShell)**:
  ```powershell
  $env:DATABASE_URL="postgresql://ranger_admin:grid_password_99@localhost:5433/morphin_grid"
  python scripts/seed.py
  ```
* **Linux / macOS (Bash)**:
  ```bash
  DATABASE_URL="postgresql://ranger_admin:grid_password_99@localhost:5433/morphin_grid" python scripts/seed.py
  ```

#### 3. Open the Dashboard
Navigate to **`http://localhost:8501`** in your browser.

---

### Option B: Starting Locally (Direct Host Execution)

If you prefer to run the pipeline services directly on your Windows host machine using your local Postgres and Redis instances:

#### 1. Setup Database & Cache
* Ensure your local PostgreSQL is running on port `5432`. Create a database named `morphin_grid` (e.g. using PGAdmin or terminal: `CREATE DATABASE morphin_grid;`).
* Ensure your local Redis server is running on port `6379`.

#### 2. Install Python Dependencies
Create a virtual environment (optional) and install requirements:
```bash
pip install -r requirements.txt
```

#### 3. Set Environment Variables & Seed Database
Set the database password (`garvit` in your case). The API will automatically seed references on startup, but you can also manually run the seed script:
* **Windows (PowerShell)**:
  ```powershell
  $env:DATABASE_URL="postgresql://postgres:garvit@localhost:5432/morphin_grid"
  $env:REDIS_URL="redis://localhost:6379/0"
  $env:CELERY_BROKER_URL="redis://localhost:6379/0"
  $env:CELERY_RESULT_BACKEND="redis://localhost:6379/0"
  python scripts/seed.py
  ```

#### 4. Run the Pipeline Services
Open three separate terminal windows in the project root folder and execute:

* **Terminal 1: FastAPI Server**
  ```bash
  $env:DATABASE_URL="postgresql://postgres:garvit@localhost:5432/morphin_grid"
  $env:REDIS_URL="redis://localhost:6379/0"
  uvicorn app.main:app --port 8000 --reload
  ```
* **Terminal 2: Celery Worker** (Windows requires `-P solo` execution pool)
  ```bash
  $env:DATABASE_URL="postgresql://postgres:garvit@localhost:5432/morphin_grid"
  $env:REDIS_URL="redis://localhost:6379/0"
  $env:CELERY_BROKER_URL="redis://localhost:6379/0"
  $env:CELERY_RESULT_BACKEND="redis://localhost:6379/0"
  celery -A app.worker.celery_app worker --loglevel=info -P solo
  ```
* **Terminal 3: Streamlit Dashboard**
  ```bash
  $env:API_URL="http://localhost:8000"
  streamlit run dashboard/app.py
  ```

---

## 🎮 Seeding Data for the Live Demo

Once started, navigate to the **Telemetry Ingestion & Replay** page on the dashboard (`http://localhost:8501`):
1. **Generate Mock Data**: (We have pre-run `python scripts/generate_corrupted_data.py` to create `clean_telemetry.csv`, `corrupted_telemetry.csv`, and `ranger_down_telemetry.csv` inside your `data/` folder).
2. **Ingest Batches**: Click the seeding buttons on the ingestion panel to upload these files.
3. **Verify Alerts**: Toggle to **Grid Status & Alerts** to view real-time activity predictions and emergency status bars.
