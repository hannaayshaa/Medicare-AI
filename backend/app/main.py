import asyncio
from contextlib import asynccontextmanager
import logging
from pathlib import Path

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.core.config import PROJECT_ROOT, settings
from app.core.database import SessionLocal
from app.routers import (
    admin,
    analytics,
    appointments,
    auth,
    chatbot,
    clinical_extras,
    departments,
    doctors,
    hospitals,
    medical_records,
    notifications,
    patients,
    prescriptions,
    queue,
)
from app.services.notification_service import process_due_reminders_and_retries

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("medicare_ai")


async def _reminder_worker():
    while True:
        try:
            await asyncio.sleep(settings.REMINDER_POLL_INTERVAL_SECONDS)
            db = SessionLocal()
            try:
                process_due_reminders_and_retries(db)
            finally:
                db.close()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Reminder scheduler iteration error: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = None
    if settings.REMINDER_SCHEDULER_ENABLED:
        task = asyncio.create_task(_reminder_worker())
        logger.info("Automated appointment reminder scheduler started.")
    yield
    if task:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="MediCare AI API",
    description=(
        "AI-Powered Multi-Hospital Appointment & Patient Management System REST & WebSocket API. "
        "Supports multi-tenant hospital isolation, RBAC (Platform Admin, Hospital Admin, Doctor, Patient), "
        "appointment scheduling, live queues, digital medical records, analytics, and AI navigation assistant."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def disable_static_cache_in_dev(request: Request, call_next):
    response = await call_next(request)
    if settings.DEBUG and (
        request.url.path == "/"
        or request.url.path.startswith(("/pages/", "/js/", "/css/"))
    ):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    return response


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "An unexpected server error occurred. Please try again later."},
    )


@app.get("/api/health", tags=["System"])
def health_check():
    return {
        "status": "healthy",
        "service": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "ai_provider": settings.AI_PROVIDER,
    }


# Register API & WebSocket routers
app.include_router(auth.router)
app.include_router(hospitals.router)
app.include_router(departments.router)
app.include_router(doctors.router)
app.include_router(patients.router)
app.include_router(appointments.router)
app.include_router(queue.router)
app.include_router(prescriptions.router)
app.include_router(medical_records.router)
app.include_router(notifications.router)
app.include_router(analytics.router)
app.include_router(chatbot.router)
app.include_router(admin.router)
app.include_router(clinical_extras.router)


# Serve frontend static files when present
FRONTEND_DIR = PROJECT_ROOT / "frontend"
if FRONTEND_DIR.exists():
    for folder in ("css", "js", "assets", "pages"):
        sub = FRONTEND_DIR / folder
        if sub.exists():
            app.mount(f"/{folder}", StaticFiles(directory=str(sub)), name=folder)

    @app.get("/", include_in_schema=False)
    def serve_index():
        return FileResponse(str(FRONTEND_DIR / "index.html"))

    @app.get("/index.html", include_in_schema=False)
    def serve_index_html():
        return FileResponse(str(FRONTEND_DIR / "index.html"))
