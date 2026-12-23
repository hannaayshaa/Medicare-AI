from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import UserRole, get_hospital_admin_hospital_id, require_roles
from app.models.user import User
from app.services.analytics_service import (
    export_appointments_csv,
    get_hospital_analytics,
    get_platform_analytics,
)

router = APIRouter(prefix="/api/analytics", tags=["Analytics"])


@router.get("/hospital")
def api_hospital_analytics(
    department_id: Optional[int] = Query(default=None),
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    current_user: User = Depends(require_roles(UserRole.HOSPITAL_ADMIN)),
    db: Session = Depends(get_db),
):
    hospital_id = get_hospital_admin_hospital_id(db, current_user)
    return get_hospital_analytics(db, hospital_id, department_id, start_date, end_date)


@router.get("/platform")
def api_platform_analytics(
    hospital_id: Optional[int] = Query(default=None),
    department_id: Optional[int] = Query(default=None),
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    current_user: User = Depends(require_roles(UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    return get_platform_analytics(db, hospital_id, department_id, start_date, end_date)


@router.get("/export-csv")
def api_export_analytics_csv(
    hospital_id: Optional[int] = Query(default=None),
    department_id: Optional[int] = Query(default=None),
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    current_user: User = Depends(require_roles(UserRole.HOSPITAL_ADMIN, UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    if current_user.role == UserRole.HOSPITAL_ADMIN.value:
        hospital_id = get_hospital_admin_hospital_id(db, current_user)

    csv_data = export_appointments_csv(db, hospital_id, department_id, start_date, end_date)
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="medicare_ai_report.csv"'},
    )
