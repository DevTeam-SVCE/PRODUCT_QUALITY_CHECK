# Product Quality Check (PQC) — Integrated System

Unified repository combining the React/Vite frontend (PQC_FRONTEND) and the FastAPI + OpenCV inspection backend (pqc-backend).

## Prerequisites
- Python 3.11+
- Node.js 18+

---

## 1. Backend Setup (pqc-backend)

Open a terminal inside pqc-backend and install dependencies:
``powershell
cd pqc-backend
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt -r requirements-api.txt -r requirements-step.txt
Create a .env file inside pqc-backend/ with:

Code snippet
PQC_DATABASE_URL=sqlite:///C:/Projects/PQC_Data/partvision.db
PQC_DATA_DIR=C:/Projects/PQC_Data
PQC_CORS_ORIGINS=http://localhost:3000
PQC_LOG_LEVEL=INFO
Create the local database tables and start the FastAPI server:

PowerShell
New-Item -ItemType Directory -Force -Path C:\Projects\PQC_Data | Out-Null
python -c "from backend.partvision_backend.db.base import Base; from backend.partvision_backend.db import models; from backend.partvision_backend.db.session import get_engine; Base.metadata.create_all(get_engine())"
python -m uvicorn backend.partvision_backend.main:app --host 127.0.0.1 --port 8000 --reload
Backend API docs will run at http://127.0.0.1:8000/docs.

# 2. Frontend Setup (PQC_FRONTEND)

Open a second terminal inside PQC_FRONTEND:

PowerShell
cd PQC_FRONTEND
Create a .env file inside PQC_FRONTEND/ with:

Code snippet
VITE_INSPECTION_API_BASE_URL=[http://127.0.0.1:8000](http://127.0.0.1:8000)
Install packages and launch the web app:

PowerShell
npm install --legacy-peer-deps
npm install react-is --legacy-peer-deps
npm run dev
Open http://localhost:3000/ in your browser.

# 3. Quick Test Workflow
Ensure both terminals (127.0.0.1:8000 and localhost:3000) are running.

Open http://localhost:3000/ and go to New Inspection.

Upload or capture a part image (e.g., pqc-backend/photo1.jpeg) and optionally upload a .step/.stp 3D reference file.

Click Continue to Inspection to view live feature measurements and the annotated overlay image.
