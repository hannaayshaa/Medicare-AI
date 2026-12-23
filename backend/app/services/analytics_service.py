from datetime import date, datetime, timedelta, timezone
from io import StringIO
from typing import Optional

import pandas as pd
from sqlalchemy.orm import Session

from app.models.appointment import Appointment, AppointmentSlot
from app.models.department import Department
from app.models.doctor import Doctor, DoctorHospital
from app.models.hospital import Hospital
from app.models.patient import Patient


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _load_appointments_df(
    db: Session,
    hospital_id: Optional[int] = None,
    department_id: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> pd.DataFrame:
    q = db.query(Appointment).filter(Appointment.deleted_at.is_(None))
    if hospital_id:
        q = q.filter(Appointment.hospital_id == hospital_id)
    if department_id:
        q = q.filter(Appointment.department_id == department_id)
    if start_date:
        q = q.filter(Appointment.appointment_date >= start_date)
    if end_date:
        q = q.filter(Appointment.appointment_date <= end_date)

    rows = []
    for a in q.all():
        rows.append(
            {
                "id": a.id,
                "appointment_code": a.appointment_code,
                "appointment_date": a.appointment_date,
                "status": a.status,
                "consultation_type": a.consultation_type,
                "hospital_id": a.hospital_id,
                "hospital_name": a.hospital.name if a.hospital else f"Hospital {a.hospital_id}",
                "department_id": a.department_id,
                "department_name": a.department.name if a.department else "General",
                "doctor_id": a.doctor_id,
                "doctor_name": a.doctor.user.full_name if a.doctor and a.doctor.user else f"Doctor {a.doctor_id}",
                "patient_name": a.patient.user.full_name if a.patient and a.patient.user else f"Patient {a.patient_id}",
            }
        )
    if not rows:
        return pd.DataFrame(
            columns=[
                "id",
                "appointment_code",
                "appointment_date",
                "status",
                "consultation_type",
                "hospital_id",
                "hospital_name",
                "department_id",
                "department_name",
                "doctor_id",
                "doctor_name",
                "patient_name",
            ]
        )
    df = pd.DataFrame(rows)
    df["appointment_date"] = pd.to_datetime(df["appointment_date"])
    return df


def get_hospital_analytics(
    db: Session,
    hospital_id: int,
    department_id: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> dict:
    today = _utcnow().date()
    df = _load_appointments_df(db, hospital_id, department_id, start_date, end_date)

    total = int(len(df))
    if total > 0:
        today_ts = pd.Timestamp(today)
        week_start = pd.Timestamp(today - timedelta(days=6))
        month_start = pd.Timestamp(today.replace(day=1))

        daily_count = int((df["appointment_date"] == today_ts).sum())
        weekly_count = int((df["appointment_date"] >= week_start).sum())
        monthly_count = int((df["appointment_date"] >= month_start).sum())

        status_counts = df["status"].value_counts().to_dict()
        completed = int(status_counts.get("completed", 0))
        cancelled = int(status_counts.get("cancelled", 0))
        pending = int(status_counts.get("pending", 0))
        confirmed = int(status_counts.get("confirmed", 0))
        no_show = int(status_counts.get("no_show", 0))

        # Daily trend (last 14 days present or date range)
        daily_series = (
            df.groupby(df["appointment_date"].dt.strftime("%Y-%m-%d"))["id"]
            .count()
            .sort_index()
        )
        daily_trend = {
            "labels": daily_series.index.tolist(),
            "values": [int(v) for v in daily_series.values.tolist()],
        }

        # Monthly trend
        monthly_series = (
            df.groupby(df["appointment_date"].dt.strftime("%Y-%m"))["id"]
            .count()
            .sort_index()
        )
        monthly_trend = {
            "labels": monthly_series.index.tolist(),
            "values": [int(v) for v in monthly_series.values.tolist()],
        }

        # Department distribution
        dept_series = df.groupby("department_name")["id"].count().sort_values(ascending=False)
        department_distribution = {
            "labels": dept_series.index.tolist(),
            "values": [int(v) for v in dept_series.values.tolist()],
        }

        # Status distribution
        status_distribution = {
            "labels": [str(k).replace("_", " ").title() for k in status_counts.keys()],
            "values": [int(v) for v in status_counts.values()],
        }
    else:
        daily_count = weekly_count = monthly_count = 0
        completed = cancelled = pending = confirmed = no_show = 0
        daily_trend = {"labels": [], "values": []}
        monthly_trend = {"labels": [], "values": []}
        department_distribution = {"labels": [], "values": []}
        status_distribution = {"labels": [], "values": []}

    # Doctor availability chart (open vs booked slots in next 14 days)
    horizon = today + timedelta(days=14)
    doc_assocs = (
        db.query(DoctorHospital)
        .filter(
            DoctorHospital.hospital_id == hospital_id,
            DoctorHospital.approval_status == "approved",
            DoctorHospital.deleted_at.is_(None),
        )
        .all()
    )
    doc_labels = []
    doc_open = []
    doc_booked = []
    for assoc in doc_assocs:
        doc = assoc.doctor
        if not doc or not doc.user:
            continue
        slots = (
            db.query(AppointmentSlot)
            .filter(
                AppointmentSlot.doctor_id == doc.id,
                AppointmentSlot.hospital_id == hospital_id,
                AppointmentSlot.slot_date >= today,
                AppointmentSlot.slot_date <= horizon,
                AppointmentSlot.is_blocked.is_(False),
            )
            .all()
        )
        doc_labels.append(doc.user.full_name)
        doc_open.append(sum(1 for s in slots if not s.is_booked))
        doc_booked.append(sum(1 for s in slots if s.is_booked))

    return {
        "summary": {
            "total_appointments": total,
            "daily_appointments": daily_count,
            "weekly_appointments": weekly_count,
            "monthly_appointments": monthly_count,
            "confirmed_appointments": confirmed,
            "completed_appointments": completed,
            "cancelled_appointments": cancelled,
            "pending_appointments": pending,
            "no_show_appointments": no_show,
        },
        "charts": {
            "daily_trend": daily_trend,
            "monthly_trend": monthly_trend,
            "department_distribution": department_distribution,
            "status_distribution": status_distribution,
            "doctor_availability": {
                "labels": doc_labels,
                "available_slots": doc_open,
                "booked_slots": doc_booked,
            },
        },
    }


def get_platform_analytics(
    db: Session,
    hospital_id: Optional[int] = None,
    department_id: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> dict:
    total_hospitals = db.query(Hospital).filter(Hospital.deleted_at.is_(None)).count()
    active_hospitals = (
        db.query(Hospital)
        .filter(Hospital.deleted_at.is_(None), Hospital.status == "approved")
        .count()
    )
    pending_hospitals = (
        db.query(Hospital)
        .filter(Hospital.deleted_at.is_(None), Hospital.status == "pending")
        .count()
    )
    total_doctors = db.query(Doctor).filter(Doctor.deleted_at.is_(None)).count()
    total_patients = db.query(Patient).filter(Patient.deleted_at.is_(None)).count()

    df = _load_appointments_df(db, hospital_id, department_id, start_date, end_date)
    total_appointments = int(len(df))

    if total_appointments > 0:
        hosp_series = df.groupby("hospital_name")["id"].count().sort_values(ascending=False)
        hospital_comparison = {
            "labels": hosp_series.index.tolist(),
            "values": [int(v) for v in hosp_series.values.tolist()],
        }

        dept_series = df.groupby("department_name")["id"].count().sort_values(ascending=False)
        department_popularity = {
            "labels": dept_series.index.tolist(),
            "values": [int(v) for v in dept_series.values.tolist()],
        }

        monthly_series = (
            df.groupby(df["appointment_date"].dt.strftime("%Y-%m"))["id"]
            .count()
            .sort_index()
        )
        monthly_activity = {
            "labels": monthly_series.index.tolist(),
            "values": [int(v) for v in monthly_series.values.tolist()],
        }

        status_counts = df["status"].value_counts().to_dict()
        status_distribution = {
            "labels": [str(k).replace("_", " ").title() for k in status_counts.keys()],
            "values": [int(v) for v in status_counts.values()],
        }
    else:
        hospital_comparison = {"labels": [], "values": []}
        department_popularity = {"labels": [], "values": []}
        monthly_activity = {"labels": [], "values": []}
        status_distribution = {"labels": [], "values": []}

    return {
        "summary": {
            "total_hospitals": total_hospitals,
            "active_hospitals": active_hospitals,
            "pending_hospitals": pending_hospitals,
            "total_doctors": total_doctors,
            "total_patients": total_patients,
            "total_appointments": total_appointments,
        },
        "charts": {
            "hospital_comparison": hospital_comparison,
            "department_popularity": department_popularity,
            "monthly_activity": monthly_activity,
            "status_distribution": status_distribution,
        },
    }


def export_appointments_csv(
    db: Session,
    hospital_id: Optional[int] = None,
    department_id: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> str:
    df = _load_appointments_df(db, hospital_id, department_id, start_date, end_date)
    buf = StringIO()
    df.to_csv(buf, index=False)
    return buf.getvalue()
