# Product Quality Check (`PQC_INTEGRATED`)

Full-stack automated visual inspection system that connects a **React + TypeScript + Vite** frontend (`PQC_FRONTEND`) with a **Python + FastAPI + OpenCV (PartVision)** inspection engine (`pqc-backend`).

---

## How It Works (Architecture & Integration)

1. **Frontend (`PQC_FRONTEND` — Port `3000`):** Handles part photo uploads, optional `.step` / `.stp` CAD reference uploads, live inspection results, interactive overlays, CSV/JSON report exports, and **History & Reports**.
2. **Backend (`pqc-backend` — Port `8000`):** Runs OpenCV/PartVision computer-vision algorithms to detect outer rim diameter, center bore, and bolt-circle holes, generates annotated inspection images, and stores results in SQLite (`partvision.db`).
3. **Integration Layer (`PQC_FRONTEND/src/data/`):**
   - `inspectionProvider.ts` connects the UI to `BackendInspectionProvider`.
   - `backendInspectionProvider.ts` sends uploaded images as `multipart/form-data` to `POST /api/v1/inspections`, selects `drawing` mode when a `.step` file is provided or `auto` mode for photo-only inspection, maps backend JSON measurements into UI feature rows, and fetches `/files` and `/report` endpoints so **History & Reports** renders past annotated images and feature tables.

---

## Project Structure

```text
PQC_INTEGRATED/
├── PQC_FRONTEND/                         # React + TypeScript + Vite web application
│   └── src/data/
│       ├── providers/inspectionProvider.ts
│       └── adapters/backendInspectionProvider.ts
├── pqc-backend/                          # FastAPI + OpenCV PartVision inspection server
│   └── backend/partvision_backend/main.py
└── README.md

## Local Setup & Run Instructions

Open **two separate PowerShell terminals** (both servers must run at the same time).

### 1. Start the FastAPI Backend (`pqc-backend`)

```powershell
cd C:\Projects\PQC_Integration\pqc-backend
.\venv\Scripts\activate
python -m uvicorn backend.partvision_backend.main:app --host 127.0.0.1 --port 8000
```

* **API Docs:** `http://127.0.0.1:8000/docs`
* **Environment (`pqc-backend/.env`):**
  ```env
  PQC_DATA_DIR=C:\Projects\PQC_Data
  PQC_CORS_ORIGINS=http://localhost:3000,[http://127.0.0.1:3000](http://127.0.0.1:3000)
  ```

### 2. Start the React Frontend (`PQC_FRONTEND`)

```powershell
cd C:\Projects\PQC_Integration\PQC_FRONTEND
npm install
npm run dev
```

* **Web App:** `http://localhost:3000/`
* **Environment (`PQC_FRONTEND/.env`):**
  ```env
  VITE_INSPECTION_API_BASE_URL=[http://127.0.0.1:8000](http://127.0.0.1:8000)
  ```

---

## Team Workflow (Pulling Latest Changes)

```powershell
cd C:\Projects\PQC_Integration
git pull origin main
```
