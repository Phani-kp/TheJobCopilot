from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import Profile, QAEntry
from ..schemas import ProfileIn, ProfileOut, QAIn, QAOut
from ..services.actionlog import log_action

router = APIRouter(prefix="/api", tags=["profile"])
MAX_UPLOAD = 10 * 1024 * 1024


@router.get("/profile", response_model=ProfileOut)
def get_profile(db: Session = Depends(get_db)):
    return db.get(Profile, 1)


@router.put("/profile", response_model=ProfileOut)
def update_profile(body: ProfileIn, db: Session = Depends(get_db)):
    p = db.get(Profile, 1)
    for k, v in body.model_dump().items():
        setattr(p, k, v.strip() if isinstance(v, str) and k != "cover_letter_template" else v)
    log_action(db, "profile_updated", "Profile saved")
    db.commit()
    return p


async def _save_pdf(upload: UploadFile, name: str) -> str:
    if not (upload.filename or "").lower().endswith(".pdf"):
        raise HTTPException(400, "Please upload a PDF file")
    data = await upload.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(400, "File larger than 10 MB")
    if not data.startswith(b"%PDF"):
        raise HTTPException(400, "File is not a valid PDF")
    # Keep the original file name so recruiters see e.g. "Jane_Doe_Resume.pdf".
    safe = "".join(c for c in (upload.filename or name) if c.isalnum() or c in "._- ").strip() or name
    folder = get_settings().uploads_dir / name
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*"):
        old.unlink()
    path = folder / safe
    path.write_bytes(data)
    return str(path)


@router.post("/profile/resume", response_model=ProfileOut)
async def upload_resume(file: UploadFile = File(...), db: Session = Depends(get_db)):
    p = db.get(Profile, 1)
    p.resume_path = await _save_pdf(file, "resume")
    log_action(db, "resume_uploaded", file.filename or "")
    db.commit()
    return p


@router.post("/profile/cover-letter", response_model=ProfileOut)
async def upload_cover_letter(file: UploadFile = File(...), db: Session = Depends(get_db)):
    p = db.get(Profile, 1)
    p.cover_letter_path = await _save_pdf(file, "cover_letter")
    db.commit()
    return p


@router.delete("/profile/cover-letter", response_model=ProfileOut)
def delete_cover_letter(db: Session = Depends(get_db)):
    p = db.get(Profile, 1)
    p.cover_letter_path = ""
    db.commit()
    return p


@router.get("/profile/resume")
def download_resume(db: Session = Depends(get_db)):
    p = db.get(Profile, 1)
    if not p.resume_path:
        raise HTTPException(404, "No resume uploaded")
    return FileResponse(p.resume_path, media_type="application/pdf")


# ---- Q&A bank ----------------------------------------------------------------------------------
@router.get("/qa", response_model=list[QAOut])
def list_qa(db: Session = Depends(get_db)):
    return db.query(QAEntry).order_by(QAEntry.id.desc()).all()


@router.post("/qa", response_model=QAOut)
def create_qa(body: QAIn, db: Session = Depends(get_db)):
    q = QAEntry(**body.model_dump(), source="manual")
    db.add(q)
    db.commit()
    return q


@router.put("/qa/{qa_id}", response_model=QAOut)
def update_qa(qa_id: int, body: QAIn, db: Session = Depends(get_db)):
    q = db.get(QAEntry, qa_id)
    if not q:
        raise HTTPException(404)
    for k, v in body.model_dump().items():
        setattr(q, k, v)
    db.commit()
    return q


@router.delete("/qa/{qa_id}")
def delete_qa(qa_id: int, db: Session = Depends(get_db)):
    q = db.get(QAEntry, qa_id)
    if q:
        db.delete(q)
        db.commit()
    return {"ok": True}
