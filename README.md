# Product Quality Check (PQC) — Integrated System

Full-stack automated part inspection system combining the **React + Vite + TypeScript** frontend (`PQC_FRONTEND`) with the **FastAPI + OpenCV/PartVision** inspection backend (`pqc-backend`).

---

## Project Structure

```text
PQC_Integration/
├── PQC_FRONTEND/          # React + Vite frontend (runs on http://localhost:3000)
│   └── src/
│       └── data/
│           ├── adapters/backendInspectionProvider.ts
│           └── providers/inspectionProvider.ts
└── pqc-backend/           # FastAPI backend & PartVision computer vision engine (runs on [http://127.0.0.1:8000](http://127.0.0.1:8000))
    └── backend/
        └── partvision_backend/
Prerequisites
Python 3.11+

Node.js 18+ & npm

1. Backend Setup (pqc-backend)
Open a terminal in pqc-backend and run:

PowerShell
cd pqc-backend
python -m venv venv
.\venv\Scripts\activate
pip install -r backend\requirements.txt
Create a .env file inside pqc-backend/ (if not already present):

Code snippet
PQC_DATA_DIR=C:\Projects\PQC_Data
PQC_CORS_ORIGINS=["http://localhost:3000","[http://127.0.0.1:3000](http://127.0.0.1:3000)"]
Start the FastAPI server:

PowerShell
python -m uvicorn backend.partvision_backend.main:app --host 127.0.0.1 --port 8000
Verify the API docs at: http://127.0.0.1:8000/docs

2. Frontend Setup (PQC_FRONTEND)
Open a second terminal in PQC_FRONTEND and run:

PowerShell
cd PQC_FRONTEND
npm install
Create a .env file inside PQC_FRONTEND/:

Code snippet
VITE_INSPECTION_API_BASE_URL=[http://127.0.0.1:8000](http://127.0.0.1:8000)
Start the development server:

PowerShell
npm run dev
Open the app in your browser at: http://localhost:3000/

3. Running an Inspection
Navigate to New Inspection (http://localhost:3000/app/inspect).

Photo-only (auto) mode: Upload or capture a part image (e.g., pqc-backend/photo1.jpeg) and click Continue to Inspection. The backend automatically detects the outer rim, center bore, and bolt-circle holes and returns an Annotated Inspection Overlay.

CAD Drawing (drawing) mode (optional): Upload a .step / .stp reference model first, then capture/upload the part image to run tolerance comparison against the reference geometry.View past inspections and reports under History & Reports.
