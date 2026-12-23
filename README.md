# MediCare AI — AI-Powered Multi-Hospital Appointment & Patient Management System

MediCare AI is a full-stack, multi-tenant healthcare management platform built with **FastAPI**, **SQLAlchemy ORM**, **MySQL 8**, **Alembic**, **Pandas**, **Chart.js**, and **HTML5 / CSS3 / Vanilla JavaScript**.

It enables patients to discover partner hospitals, browse medical departments and approved doctors, receive smart appointment recommendations, book slots without double-booking, track live clinic queues via WebSockets, manage digital medical records and PDF prescriptions, and interact with a safety-first AI Healthcare Assistant.

---

## Table of Contents
1. [Problem Statement & Objectives](#problem-statement--objectives)
2. [Key Features](#key-features)
3. [Technology Stack](#technology-stack)
4. [System & Multi-Hospital Architecture](#system--multi-hospital-architecture)
5. [Database Architecture (MySQL 8)](#database-architecture-mysql-8)
6. [Folder Structure](#folder-structure)
7. [Installation & MySQL 8 Setup](#installation--mysql-8-setup)
8. [Running the Application](#running-the-application)
9. [Demo Accounts & Seed Data](#demo-accounts--seed-data)
10. [API & Postman Documentation](#api--postman-documentation)
11. [Testing Instructions](#testing-instructions)
12. [Screenshots & UI Overview](#screenshots--ui-overview)
13. [Future Enhancements](#future-enhancements)

---

## Problem Statement & Objectives

Healthcare seekers often navigate fragmented hospital portals, opaque doctor schedules, long physical waiting queues, and scattered paper prescriptions. Hospital administrators also need isolated multi-tenant operations without exposing private clinical records across organizations.

**Objectives:**
- Unify multiple hospitals, departments, doctors, and patients into a single modern platform with strict tenant isolation.
- Guarantee conflict-free appointment scheduling with database-level locking and cross-hospital doctor overlap checks.
- Provide real-time clinic queue transparency via WebSockets.
- Deliver six integrated advanced modules: AI Healthcare Assistant, Smart Appointment Recommendation, Live Queue Management, Automated Appointment Reminders, Digital Patient Records (with PDF prescriptions), and Interactive Hospital Analytics.

---

## Key Features

### Four Role-Based Portals
- **Patient Portal** (`frontend/pages/patient-dashboard.html`): Overview KPIs, hospital/doctor search, 12-step booking wizard, appointment rescheduling/cancellation, live queue tracking, medical document uploads, consultation notes, PDF prescription downloads, AI assistant, and notification preferences.
- **Doctor Workspace** (`frontend/pages/doctor-dashboard.html`): Daily/upcoming schedule, appointment approval/status updates, custom interactive calendar, weekly availability & slot generator, date blocking, authorized patient medical history, consultation notes, prescription builder, and live queue controls (`Call Next`, `Start Consultation`, `Complete`, `Skip`).
- **Hospital Admin Dashboard** (`frontend/pages/hospital-admin-dashboard.html`): Strict hospital-scoped administration for hospital profile, department CRUD, doctor creation and verification/approval, appointment monitoring, queue overview, and interactive Chart.js analytics with CSV export.
- **Platform Super Admin Dashboard** (`frontend/pages/platform-admin-dashboard.html`): Multi-hospital onboarding/approval/suspension, hospital administrator assignment, platform user status management, cross-platform analytics, system configuration view, and security audit logs.

### Six Advanced Modules
1. **AI Healthcare Assistant** (`backend/app/services/ai_service.py`): Floating widget + dedicated chat page supporting OpenAI-compatible LLM APIs, local Ollama (`OLLAMA_BASE_URL`), and an intelligent rule-based fallback. Suggests specialties/hospitals/doctors with direct **Book Appointment** buttons, enforces non-diagnostic disclaimers, and flags emergency symptoms immediately.
2. **Smart Appointment Recommendation** (`backend/app/services/recommendation_service.py`): Transparently scores and ranks doctors and open slots by department, hospital preference, date, time window (`morning`/`afternoon`/`evening`), and consultation type with clear human-readable explanations.
3. **Live Queue Management** (`backend/app/services/queue_service.py`, `/ws/queue/{hospital_id}/{doctor_id}`): Generates sequential check-in tokens (`Q-H{hospital_id}D{doctor_id}-{seq}`), recalculates positions and approximate wait times, and broadcasts real-time updates over WebSockets.
4. **Automated Appointment Reminders** (`backend/app/services/notification_service.py`): Background scheduler dispatching 24-hour and 1-hour appointment reminders via in-app notifications and SMTP email, with deduplication keys (`dedup_key`) and retry handling (up to 3 attempts).
5. **Digital Patient Records & PDF Prescriptions** (`backend/app/services/medical_record_service.py`, `backend/app/utils/pdf_generator.py`): Consultation notes, ReportLab PDF prescription generation, validated document uploads (`.pdf`, `.jpg`, `.png`, `.webp`, `.txt`, max 10 MB), role-based access enforcement, and `audit_logs` tracking.
6. **Hospital & Platform Analytics** (`backend/app/services/analytics_service.py`): Real-time SQLAlchemy + Pandas aggregations rendered with Chart.js (daily line, monthly bar, department doughnut, status pie, doctor slot availability, hospital comparison), date/hospital/department filters, and CSV export.

---

## Technology Stack

- **Backend:** Python, FastAPI, SQLAlchemy ORM, Pydantic, Alembic, PyJWT, `bcrypt`, Pandas, ReportLab, HTTPX, WebSockets
- **Frontend:** HTML5, CSS3, Vanilla JavaScript, Fetch API, Chart.js, Custom `MediCalendar` JavaScript component
- **Database:** MySQL 8 (`medicare_ai`) via `pymysql` + `cryptography`
- **AI Integration:** Configurable OpenAI-compatible API, optional local Ollama, and built-in rule-based fallback

---

## System & Multi-Hospital Architecture

```text
+-----------------------+       REST (HTTPS/JSON) & WS        +-------------------------+
|  Vanilla JS Frontend  | <---------------------------------> |     FastAPI Backend     |
|  (Public + 4 Portals) |                                     |  JWT + RBAC + Tenants   |
+-----------------------+                                     +------------+------------+
                                                                           |
        +------------------------------------------------------------------+
        |                               |                                  |
        v                               v                                  v
+---------------+             +-------------------+             +--------------------+
|   MySQL 8     |             |  Background Jobs  |             |    AI Provider     |
| (medicare_ai) |             | 24h/1h Reminders  |             | OpenAI / Ollama /  |
|  20 Tables    |             |  & Email Retries  |             | Rule-Based Engine  |
+---------------+             +-------------------+             +--------------------+
```

**Multi-Tenant Isolation:**
- Hospital Admins are bound to `hospital_admins.hospital_id` and verified server-side on every request via `enforce_hospital_access()`.
- Doctors can associate with multiple hospitals (`doctor_hospitals`) and are verified/approved per hospital before becoming publicly bookable.
- Patients access only their own appointments, tokens, documents, and prescriptions.
- Platform Admins oversee hospitals and platform analytics without unrestricted access to private patient medical documents.

---

## Database Architecture (MySQL 8)

Database name: `medicare_ai` (20 normalized tables managed by Alembic):

1. `users`
2. `patients`
3. `doctors`
4. `hospitals`
5. `hospital_admins`
6. `departments`
7. `doctor_hospitals`
8. `doctor_availability`
9. `appointment_slots` *(Unique constraint on `doctor_id, hospital_id, slot_date, start_time` + row locking)*
10. `appointments`
11. `queue_tokens`
12. `consultation_records`
13. `prescriptions`
14. `prescription_items`
15. `medical_documents`
16. `notifications`
17. `notification_preferences`
18. `chatbot_conversations`
19. `chatbot_messages`
20. `audit_logs`

---

## Folder Structure

```text
Medicare AI/
├── backend/
│   ├── alembic/
│   │   ├── versions/
│   │   └── env.py
│   ├── app/
│   │   ├── core/          # config.py, database.py, security.py, permissions.py
│   │   ├── models/        # 20 SQLAlchemy ORM models
│   │   ├── schemas/       # Pydantic request/response schemas
│   │   ├── routers/       # 13 REST & WebSocket routers
│   │   ├── services/      # Auth, booking, recommendation, queue, notifications, records, analytics, AI
│   │   ├── utils/         # email.py, pdf_generator.py, file_storage.py, audit.py
│   │   ├── tests/         # Pytest integration & security test suite
│   │   └── main.py
│   ├── alembic.ini
│   ├── pytest.ini
│   ├── requirements.txt
│   ├── seed.py
│   └── .env.example
├── frontend/
│   ├── index.html
│   ├── pages/             # 16 HTML pages (public, booking, 4 dashboards, standalone views)
│   ├── css/               # style.css, components.css, dashboard.css, responsive.css
│   ├── js/                # api.js, auth.js, main.js, hospitals.js, doctors.js, appointments.js, ...
│   └── assets/images/     # Custom SVG logo, hero illustration, hospital & doctor avatars
├── docs/
│   └── MediCare_AI.postman_collection.json
└── README.md
```

---

## Installation & MySQL 8 Setup

### 1. Create Python Virtual Environment & Install Dependencies
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
```

### 2. Configure MySQL 8 Database
Ensure MySQL Server 8.0 is running, then create the `medicare_ai` database:
```sql
CREATE DATABASE IF NOT EXISTS medicare_ai CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

### 3. Configure Environment Variables
Copy `backend\.env.example` to `backend\.env` and update your MySQL credentials, `SECRET_KEY`, optional `AI_PROVIDER` (`openai_compatible`, `ollama`, or `rule_based`), and optional SMTP settings:
```powershell
Copy-Item backend\.env.example backend\.env
```

### 4. Run Alembic Migrations & Seed Demo Data
```powershell
cd backend
alembic upgrade head
python seed.py
```
To wipe and reseed fresh demo data at any time:
```powershell
python seed.py --reset
```

---

## Running the Application

Start the FastAPI backend (which also serves the frontend at `http://127.0.0.1:8000`):
```powershell
cd backend
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- **Website Home:** `http://127.0.0.1:8000/`
- **Swagger API Docs:** `http://127.0.0.1:8000/docs`
- **ReDoc API Docs:** `http://127.0.0.1:8000/redoc`

*(Optionally, you may also serve `frontend/` on port `5500` via Live Server; CORS is pre-configured in `.env.example`.)*

---

## Demo Accounts & Seed Data

`seed.py` creates **3 hospitals**, **8 departments per hospital**, **15 doctors**, **20 patients**, availability slots, sample appointments, queue tokens, consultation records, prescriptions, and notifications.

| Role | Email | Password |
| :--- | :--- | :--- |
| **Platform Admin** | `platform.admin@medicare-ai.com` | `MediCare@123` |
| **Hospital Admin** (Apex Care) | `hospital.admin@medicare-ai.com` | `MediCare@123` |
| **Doctor** (Dr. Ananya Sharma) | `doctor@medicare-ai.com` | `MediCare@123` |
| **Patient** (Riya Sharma) | `patient@medicare-ai.com` | `MediCare@123` |

*(Quick-fill buttons for all 4 roles are also available on `/pages/login.html`.)*

---

## API & Postman Documentation

- Interactive Swagger UI: `http://127.0.0.1:8000/docs`
- OpenAPI Schema: `http://127.0.0.1:8000/openapi.json`
- Postman Collection: Import `docs/MediCare_AI.postman_collection.json` into Postman.

---

## Testing Instructions

Run the automated test suite with `pytest`:
```powershell
cd backend
pytest -v
```
Tests verify:
- Registration, login, invalid credentials, forgot/reset password, and RBAC
- Doctor approval workflow and cross-hospital admin isolation
- Double-booking prevention, atomic rescheduling, and cancellation slot release
- Live queue check-in, position calculation, and hospital isolation
- Document upload validation, strict medical record privacy controls, and PDF prescription generation
- Real database analytics aggregations, filters, and CSV export
- AI assistant specialty navigation, fallback behavior, and emergency red-flag safety rules
- Health and static frontend page routing

---

## Screenshots & UI Overview

- **Public Website:** Blue-and-white hero (`"Your Health, Our Priority."`), multi-parameter search bar, featured hospitals, popular departments, top doctors, and floating AI assistant.
- **Dashboards:** Responsive card-based layouts with dark navy sidebars, KPI cards, interactive `MediCalendar`, Chart.js analytics graphs, toast notifications, and confirmation modals.

---

## Future Enhancements

- WebRTC video rooms for online consultations.
- Multi-language patient localization.
- HL7/FHIR clinical record interoperability export.
- SMS/WhatsApp reminder gateway integration alongside SMTP email.
