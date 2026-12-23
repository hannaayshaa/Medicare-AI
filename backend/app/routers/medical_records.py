from datetime import datetime, timezone
import os
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import UserRole, get_current_user, require_roles
from app.models.medical_record import ConsultationRecord, MedicalDocument
from app.models.user import User
from app.schemas.advanced import MedicalDocumentResponse
from app.schemas.prescription import ConsultationRecordCreate, ConsultationRecordResponse
from app.services.medical_record_service import (
    authorize_patient_record_access,
    create_or_update_consultation_record,
    serialize_consultation_record,
)
from app.utils.audit import write_audit_log
from app.utils.file_storage import remove_stored_file, save_medical_document

router = APIRouter(prefix="/api/medical-records", tags=["Digital Medical Records"])


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


@router.post("/consultations", response_model=ConsultationRecordResponse, status_code=status.HTTP_201_CREATED)
def api_save_consultation_record(
    payload: ConsultationRecordCreate,
    current_user: User = Depends(require_roles(UserRole.DOCTOR)),
    db: Session = Depends(get_db),
):
    if not current_user.doctor_profile:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor profile missing.")
    rec = create_or_update_consultation_record(
        db, current_user.doctor_profile.id, current_user.id, payload
    )
    return serialize_consultation_record(rec)


@router.get("/consultations", response_model=List[ConsultationRecordResponse])
def api_list_consultation_records(
    patient_id: Optional[int] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role == UserRole.PATIENT.value:
        if not current_user.patient_profile:
            return []
        target_id = current_user.patient_profile.id
        records = (
            db.query(ConsultationRecord)
            .filter(ConsultationRecord.patient_id == target_id)
            .order_by(ConsultationRecord.created_at.desc())
            .all()
        )
        return [serialize_consultation_record(r) for r in records]

    if current_user.role == UserRole.DOCTOR.value:
        if not current_user.doctor_profile:
            return []
        if patient_id is not None:
            authorize_patient_record_access(db, current_user, patient_id, "VIEW_CONSULTATION_RECORDS")
            records = (
                db.query(ConsultationRecord)
                .filter(ConsultationRecord.patient_id == patient_id)
                .order_by(ConsultationRecord.created_at.desc())
                .all()
            )
            return [serialize_consultation_record(r) for r in records]
        records = (
            db.query(ConsultationRecord)
            .filter(ConsultationRecord.doctor_id == current_user.doctor_profile.id)
            .order_by(ConsultationRecord.created_at.desc())
            .all()
        )
        return [serialize_consultation_record(r) for r in records]

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Access denied: clinical consultation notes are restricted.",
    )


@router.post("/documents", response_model=MedicalDocumentResponse, status_code=status.HTTP_201_CREATED)
async def api_upload_document(
    title: str = Form(...),
    document_type: str = Form("medical_report"),
    appointment_id: Optional[int] = Form(None),
    notes: Optional[str] = Form(None),
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles(UserRole.PATIENT)),
    db: Session = Depends(get_db),
):
    if not current_user.patient_profile:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient profile missing.")
    pat_id = current_user.patient_profile.id
    safe_name, stored_path, mime, size = await save_medical_document(file, pat_id)

    doc = MedicalDocument(
        patient_id=pat_id,
        appointment_id=appointment_id,
        uploaded_by_user_id=current_user.id,
        document_type=document_type,
        title=title.strip(),
        file_name=safe_name,
        stored_path=stored_path,
        mime_type=mime,
        file_size_bytes=size,
        notes=notes,
    )
    db.add(doc)
    db.flush()
    write_audit_log(
        db,
        action="MEDICAL_DOCUMENT_UPLOADED",
        resource_type="medical_document",
        resource_id=str(doc.id),
        actor_user_id=current_user.id,
        actor_role=current_user.role,
        details={"title": doc.title, "mime_type": mime, "size": size},
    )
    db.commit()
    db.refresh(doc)
    return doc


@router.get("/documents", response_model=List[MedicalDocumentResponse])
def api_list_documents(
    patient_id: Optional[int] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role == UserRole.PATIENT.value:
        if not current_user.patient_profile:
            return []
        target_id = current_user.patient_profile.id
    elif current_user.role == UserRole.DOCTOR.value:
        if patient_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="patient_id is required when viewing patient documents as a doctor.",
            )
        authorize_patient_record_access(db, current_user, patient_id, "LIST_MEDICAL_DOCUMENTS")
        target_id = patient_id
    else:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: medical documents are restricted to the patient and authorized treating doctors.",
        )

    return (
        db.query(MedicalDocument)
        .filter(
            MedicalDocument.patient_id == target_id,
            MedicalDocument.deleted_at.is_(None),
        )
        .order_by(MedicalDocument.created_at.desc())
        .all()
    )


@router.get("/documents/{document_id}/download")
def api_download_document(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = (
        db.query(MedicalDocument)
        .filter(MedicalDocument.id == document_id, MedicalDocument.deleted_at.is_(None))
        .first()
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    authorize_patient_record_access(db, current_user, doc.patient_id, "DOWNLOAD_MEDICAL_DOCUMENT")
    if not os.path.exists(doc.stored_path):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored file missing.")

    return FileResponse(
        path=doc.stored_path,
        media_type=doc.mime_type,
        filename=doc.file_name,
    )


@router.delete("/documents/{document_id}")
def api_delete_document(
    document_id: int,
    current_user: User = Depends(require_roles(UserRole.PATIENT)),
    db: Session = Depends(get_db),
):
    doc = (
        db.query(MedicalDocument)
        .filter(MedicalDocument.id == document_id, MedicalDocument.deleted_at.is_(None))
        .first()
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    if not current_user.patient_profile or doc.patient_id != current_user.patient_profile.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    doc.deleted_at = _utcnow()
    remove_stored_file(doc.stored_path)
    write_audit_log(
        db,
        action="MEDICAL_DOCUMENT_DELETED",
        resource_type="medical_document",
        resource_id=str(doc.id),
        actor_user_id=current_user.id,
        actor_role=current_user.role,
    )
    db.commit()
    return {"message": "Medical document deleted."}
