# Enterprise TPRM Workbench

A local-first **Third-Party Risk Management (TPRM)** and GRC platform built with **FastAPI**, **PostgreSQL**, **React + Vite**, and **Ollama** (`qwen3:8b`).

## Core Capabilities

- **Executive Dashboard:** Portfolio KPIs, Recharts compliance posture breakdown, 5x5 risk heatmap, 4th-party concentration risk alerts, and Master Risk Register with **POA&M (.xlsx)** export.
- **Vendor Lifecycle & Tiering:** Automated Inherent Risk Tiering calculator (Tier 1-4), subprocessor tracking, contact management, and review cadence scheduling.
- **AI-Powered Assessments:** Drag-and-drop evidence ingestion (PDF, DOCX, XLSX, CSV, MD) with SHA-256 hashing, async Ollama control evaluation with live progress tracking, HITL overrides, and **Board-Ready PDF Executive Reports**.
- **Risk Exceptions & Compensating Controls:** Formal risk acceptance workflow with owner assignment, compensating control documentation, and expiration tracking.
- **Questionnaires & Standards Library:** Custom vendor security questionnaires mapped to SOC 2, NIST 800-53, PCI-DSS, HIPAA, GDPR, CMMC, and AI Governance controls.
- **Tamper-Evident Audit Ledger:** Cryptographic SHA-256 hash-chain verification across all governance actions with side-by-side `before_state` / `after_state` JSON diffs.
- **Command Palette:** Instant `Cmd+K` / `Ctrl+K` navigation across tabs, vendors, and compliance standards.

## Architecture

| Layer | Technology | Port |
|---|---|---|
| Frontend | React, TypeScript, Vite, Recharts, Lucide | `5174` |
| Backend API | FastAPI, Uvicorn, Psycopg, fpdf2, openpyxl | `8000` |
| Database | PostgreSQL (Docker Compose) | `5432` |
| Local AI Engine | Ollama (`qwen3:8b`) | `11434` |

## Quick Start

1. **Prerequisites:** Docker Engine, Python 3.11+, Node.js 20+, and Ollama with `qwen3:8b` pulled (`ollama pull qwen3:8b`).
2. **Install dependencies:**
```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cd frontend && npm install && cd ..
```
3. **Seed demo data for all 16 modules (optional):** start PostgreSQL and apply migrations first (running `./start.sh` once does both). Re-running adds nothing twice.
```bash
.venv/bin/python backend/seed_demo.py
```
4. **Launch the full stack:**
```bash
./start.sh
```
This starts PostgreSQL, applies any new migrations, then runs FastAPI and Vite. Ctrl+C stops both servers; PostgreSQL keeps running.

Open **http://127.0.0.1:5174** (API docs at **http://127.0.0.1:8000/docs**).
