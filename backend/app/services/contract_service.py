import shutil
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.contract import Contract
from app.services import audit_service
from app.utils.enums import FILE_TYPES


def _upload_dir() -> Path:
    p = Path(settings.UPLOAD_DIR).resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


def resolve_path(file_path: str) -> str:
    """Return an absolute path for file_path, resolving relative paths against UPLOAD_DIR."""
    p = Path(file_path)
    if p.is_absolute():
        return str(p)
    # Legacy relative path like "uploads/abc.pdf" — resolve via the absolute upload dir
    return str(_upload_dir() / p.name)


def _save_file(file: UploadFile) -> tuple[str, str, int]:
    """
    Persist the uploaded file to UPLOAD_DIR.
    Returns (stored_path, file_type, size_bytes) with an absolute stored_path.
    """
    suffix = Path(file.filename or "").suffix.lower().lstrip(".")
    if suffix not in FILE_TYPES:
        suffix = "pdf"
    filename = f"{uuid.uuid4().hex}.{suffix}"
    dest = _upload_dir() / filename
    with dest.open("wb") as out:
        shutil.copyfileobj(file.file, out)
    size = dest.stat().st_size
    return str(dest), suffix, size


def create_contract(
    db: Session,
    *,
    owner_id: int,
    file: UploadFile,
    title: str | None = None,
    description: str | None = None,
    contract_type: str | None = None,
    department: str | None = None,
    jurisdiction: str | None = None,
    governing_law: str | None = None,
    data_region: str | None = None,
    counterparty_name: str | None = None,
    counterparty_email: str | None = None,
    effective_date: date | None = None,
    expiry_date: date | None = None,
) -> Contract:
    file_path, file_type, size = _save_file(file)

    contract = Contract(
        original_filename=file.filename or "unknown",
        file_path=file_path,
        original_pdf_url=file_path if file_type == "pdf" else None,
        file_type=file_type,
        file_size_bytes=size,
        title=title,
        description=description,
        contract_type=contract_type,
        department=department,
        jurisdiction=jurisdiction,
        governing_law=governing_law,
        data_region=data_region,
        counterparty_name=counterparty_name,
        counterparty_email=counterparty_email,
        effective_date=effective_date,
        expiry_date=expiry_date,
        lifecycle_status="draft",
        owner_id=owner_id,
    )
    db.add(contract)
    db.flush()  # get ID before audit log

    try:
        from app.services import version_service
        version_service.ensure_initial_version(db, contract, owner_id)
    except Exception:
        # Keep upload resilient even for stub/corrupt PDFs; versioning can be retried later.
        pass

    audit_service.log(
        db,
        entity_type="contract",
        entity_id=contract.id,
        action="created",
        user_id=owner_id,
        new_value={"lifecycle_status": "draft", "title": title},
    )
    db.commit()
    db.refresh(contract)
    return contract


def get_contract(db: Session, contract_id: int) -> Contract | None:
    return db.query(Contract).filter(Contract.id == contract_id).first()


def list_contracts(
    db: Session,
    *,
    lifecycle_status: str | None = None,
    jurisdiction: str | None = None,
    contract_type: str | None = None,
    counterparty: str | None = None,
    department: str | None = None,
    owner_id: int | None = None,
    expiring_in: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    skip: int = 0,
    limit: int = 50,
) -> tuple[list[Contract], int]:
    q = db.query(Contract)

    if lifecycle_status:
        q = q.filter(Contract.lifecycle_status == lifecycle_status)
    if jurisdiction:
        q = q.filter(Contract.jurisdiction == jurisdiction)
    if contract_type:
        q = q.filter(Contract.contract_type == contract_type)
    if counterparty:
        pattern = f"%{counterparty}%"
        q = q.filter(Contract.counterparty_name.ilike(pattern))
    if department:
        q = q.filter(Contract.department.ilike(f"%{department}%"))
    if owner_id:
        q = q.filter(Contract.owner_id == owner_id)
    if expiring_in is not None:
        cutoff = datetime.utcnow().date() + timedelta(days=expiring_in)
        q = q.filter(Contract.expiry_date <= cutoff)
    if date_from:
        q = q.filter(Contract.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        q = q.filter(Contract.created_at <= datetime.combine(date_to, datetime.max.time()))

    q = q.order_by(Contract.created_at.desc())
    total = q.count()
    return q.offset(skip).limit(limit).all(), total


def update_contract(
    db: Session,
    contract: Contract,
    data: dict,
    user_id: int,
) -> Contract:
    previous = {k: getattr(contract, k) for k in data if hasattr(contract, k)}
    for key, value in data.items():
        if value is not None and hasattr(contract, key):
            setattr(contract, key, value)

    audit_service.log(
        db,
        entity_type="contract",
        entity_id=contract.id,
        action="updated",
        user_id=user_id,
        previous_value=previous,
        new_value=data,
    )
    db.commit()
    db.refresh(contract)
    return contract


def delete_contract(db: Session, contract: Contract, user_id: int) -> None:
    audit_service.log(
        db,
        entity_type="contract",
        entity_id=contract.id,
        action="deleted",
        user_id=user_id,
        previous_value={"lifecycle_status": contract.lifecycle_status, "title": contract.title},
    )
    db.delete(contract)
    db.commit()


def to_csv_row(contract: Contract) -> list[str]:
    return [
        str(contract.id),
        contract.title or "",
        contract.lifecycle_status,
        contract.contract_type or "",
        contract.jurisdiction or "",
        contract.counterparty_name or "",
        contract.department or "",
        str(contract.expiry_date or ""),
        str(contract.created_at.date()),
    ]


CSV_HEADERS = [
    "id", "title", "lifecycle_status", "contract_type",
    "jurisdiction", "counterparty_name", "department",
    "expiry_date", "created_at",
]


def generate_reviewed_pdf(contract: Contract) -> str:
    """
    Produce a signing-ready document from reviewed_content, preserving the
    original file's formatting.

    - PDF  → diff applied in-place via PyMuPDF (white-out + text overlay)
    - DOCX → diff applied in-place via python-docx (paragraph text replacement)

    Returns absolute path to the generated file (same extension as original).
    """
    original_path = resolve_path(contract.file_path)
    suffix = Path(original_path).suffix.lower()
    out_name = f"{uuid.uuid4().hex}_reviewed{suffix}"
    output_path = str(_upload_dir() / out_name)

    reviewed_text = contract.reviewed_content or ""

    if suffix == ".pdf":
        _apply_diff_to_pdf(original_path, reviewed_text, output_path)
    elif suffix in (".docx", ".doc"):
        _apply_diff_to_docx(original_path, reviewed_text, output_path)
    else:
        _fallback_plain_pdf(contract, output_path)

    return output_path


def _apply_diff_to_pdf(original_path: str, reviewed_text: str, output_path: str) -> None:
    """
    Diff reviewed_text against extracted PDF lines.
    Changed lines are whited-out and overlaid with the new text at the
    same position and font size, preserving all unchanged content exactly.

    Uses get_text() without flags to match the text the reviewer saw in the
    /preview endpoint — ensuring the diff compares apples to apples.
    """
    import difflib
    import fitz  # PyMuPDF

    doc = fitz.open(original_path)

    # Collect every non-empty line with its page index, bounding box, and font size.
    # No TEXT_PRESERVE_WHITESPACE flag — must match what page.get_text() returns
    # (which is what the /preview endpoint serves to the reviewer).
    original_spans: list[tuple[int, fitz.Rect, str, float]] = []
    for page_idx, page in enumerate(doc):
        data = page.get_text("dict")
        for block in data.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                spans = line.get("spans", [])
                if not spans:
                    continue
                line_text = "".join(s["text"] for s in spans).strip()
                if not line_text:
                    continue
                bbox = fitz.Rect(line["bbox"])
                avg_size = sum(s["size"] for s in spans) / len(spans)
                original_spans.append((page_idx, bbox, line_text, avg_size))

    original_lines = [s[2] for s in original_spans]
    reviewed_lines = [l.strip() for l in reviewed_text.splitlines() if l.strip()]

    # If the diff produces no useful mapping (severe extraction mismatch), fall back
    # to a clean plain-text PDF so the reviewer's changes are never silently lost.
    matcher = difflib.SequenceMatcher(None, original_lines, reviewed_lines, autojunk=False)
    opcodes = matcher.get_opcodes()
    equal_count = sum(i2 - i1 for tag, i1, i2, _, _ in opcodes if tag == "equal")
    if original_lines and equal_count / len(original_lines) < 0.2:
        # Fewer than 20 % of original lines matched — extraction mismatch; use plain PDF
        _write_plain_pdf_from_text(reviewed_text, output_path)
        doc.close()
        return

    # Track positions for inserting new lines added by the reviewer.
    # anchor_bbox[i] = bbox of original_spans[i], used to place inserts nearby.
    last_touched_bbox: fitz.Rect | None = None
    last_touched_page: int = 0
    last_touched_fontsize: float = 9.0

    for tag, i1, i2, j1, j2 in opcodes:
        if tag == "equal":
            # Keep track of the last "known good" position so inserts have an anchor.
            if i2 > i1:
                last_touched_page, last_touched_bbox, _, last_touched_fontsize = original_spans[i2 - 1]
            continue

        if tag in ("replace", "delete"):
            # White out original lines; overlay replacement text where it exists.
            for k in range(i1, i2):
                page_idx, bbox, _, fontsize = original_spans[k]
                reviewed_idx = j1 + (k - i1)
                new_text = reviewed_lines[reviewed_idx] if tag == "replace" and reviewed_idx < j2 else ""
                page = doc[page_idx]
                expanded = bbox + (-1, -1, 1, 1)
                page.draw_rect(expanded, color=(1, 1, 1), fill=(1, 1, 1))
                if new_text:
                    page.insert_textbox(
                        expanded,
                        new_text,
                        fontsize=max(7.0, fontsize),
                        fontname="helv",
                        color=(0, 0, 0),
                    )
                last_touched_bbox = bbox
                last_touched_page = page_idx
                last_touched_fontsize = fontsize

            # For replace blocks where reviewer added MORE lines than original,
            # append the overflow lines right below the last whited-out line.
            if tag == "replace" and (j2 - j1) > (i2 - i1) and last_touched_bbox is not None:
                overflow_lines = reviewed_lines[j1 + (i2 - i1): j2]
                _append_lines_below(doc, last_touched_page, last_touched_bbox,
                                    overflow_lines, last_touched_fontsize)

        elif tag == "insert":
            # Pure insertions: reviewer added content that has no counterpart in original.
            # Place it below the last known position on the page.
            if last_touched_bbox is not None:
                insert_lines = reviewed_lines[j1:j2]
                _append_lines_below(doc, last_touched_page, last_touched_bbox,
                                    insert_lines, last_touched_fontsize)

    doc.save(output_path)
    doc.close()


def _append_lines_below(
    doc,
    page_idx: int,
    anchor_bbox,
    lines: list[str],
    fontsize: float,
) -> None:
    """Insert additional text lines immediately below anchor_bbox on the given page."""
    import fitz
    page = doc[page_idx]
    line_height = max(7.0, fontsize) * 1.4
    x0 = anchor_bbox.x0
    x1 = anchor_bbox.x1
    y = anchor_bbox.y1 + 2
    for text in lines:
        rect = fitz.Rect(x0, y, x1, y + line_height)
        page.draw_rect(rect, color=(1, 1, 1), fill=(1, 1, 1))
        page.insert_textbox(rect, text, fontsize=max(7.0, fontsize), fontname="helv", color=(0, 0, 0))
        y += line_height


def _write_plain_pdf_from_text(text: str, output_path: str) -> None:
    """Fallback: render the full reviewed text as a plain PDF (no format preservation)."""
    from fpdf import FPDF
    pdf = FPDF()
    pdf.set_margins(20, 20, 20)
    pdf.add_page()
    pdf.set_font("Helvetica", "", 11)
    for line in text.splitlines():
        pdf.multi_cell(0, 6, line if line.strip() else " ")
    pdf.output(output_path)


def _apply_diff_to_docx(original_path: str, reviewed_text: str, output_path: str) -> None:
    """
    Diff reviewed_text against DOCX paragraphs.
    Changed paragraphs are replaced in-place, preserving run styles.
    """
    import difflib
    import docx as docx_lib

    doc = docx_lib.Document(original_path)
    non_empty_paras = [p for p in doc.paragraphs if p.text.strip()]
    original_texts = [p.text.strip() for p in non_empty_paras]
    reviewed_lines = [l.strip() for l in reviewed_text.splitlines() if l.strip()]

    matcher = difflib.SequenceMatcher(None, original_texts, reviewed_lines, autojunk=False)
    replace_map: dict[int, str | None] = {}
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        for k in range(i1, i2):
            replace_map[k] = reviewed_lines[j1 + (k - i1)] if tag == "replace" and (k - i1) < (j2 - j1) else None

    para_idx = 0
    for para in doc.paragraphs:
        if not para.text.strip():
            continue
        if para_idx in replace_map:
            new_text = replace_map[para_idx]
            if new_text is None:
                for run in para.runs:
                    run.text = ""
            elif para.runs:
                para.runs[0].text = new_text
                for run in para.runs[1:]:
                    run.text = ""
            else:
                para.add_run(new_text)
        para_idx += 1

    doc.save(output_path)


def _fallback_plain_pdf(contract: Contract, output_path: str) -> None:
    """Last-resort: plain Helvetica PDF. Only reached for unsupported file types."""
    from fpdf import FPDF
    from datetime import datetime as _dt

    pdf = FPDF()
    pdf.set_margins(20, 20, 20)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 13)
    pdf.multi_cell(0, 8, contract.title or "Contract")
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(120, 120, 120)
    pdf.cell(0, 6, f"Reviewed version — {_dt.now().strftime('%Y-%m-%d')}", ln=True)
    pdf.set_text_color(0, 0, 0)
    pdf.ln(4)
    pdf.set_font("Helvetica", "", 11)
    pdf.multi_cell(0, 6, contract.reviewed_content or "")
    pdf.output(output_path)


def get_final_preview_pdf(contract: Contract) -> str:
    """
    Return path to a PDF suitable for browser preview of the final signing document.

    - No reviewed_content + PDF original  → original file (no changes)
    - No reviewed_content + DOCX original → text-extracted PDF preview of original
    - reviewed_content   + PDF original  → diff-applied PDF (format preserved)
    - reviewed_content   + DOCX original → diff-applied DOCX → text-extracted PDF
    """
    import os as _os
    import tempfile

    from app.db import SessionLocal
    from app.services import version_service

    if contract.current_version_id:
        db = SessionLocal()
        try:
            return version_service.generate_final_pdf_path(db, contract)
        finally:
            db.close()

    original_path = resolve_path(contract.file_path)
    suffix = Path(original_path).suffix.lower()

    if not contract.reviewed_content:
        if suffix == ".pdf":
            return original_path
        out = str(_upload_dir() / f"{uuid.uuid4().hex}_orig_preview.pdf")
        _docx_to_preview_pdf(original_path, contract.title, out)
        return out

    if suffix == ".pdf":
        out = str(_upload_dir() / f"{uuid.uuid4().hex}_final.pdf")
        _apply_diff_to_pdf(original_path, contract.reviewed_content, out)
        return out

    # DOCX: apply diff → temp DOCX → preview PDF
    with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tmp:
        tmp_path = tmp.name
    try:
        _apply_diff_to_docx(original_path, contract.reviewed_content, tmp_path)
        out = str(_upload_dir() / f"{uuid.uuid4().hex}_final.pdf")
        _docx_to_preview_pdf(tmp_path, contract.title, out)
    finally:
        _os.unlink(tmp_path)
    return out


def _docx_to_preview_pdf(docx_path: str, title: str | None, output_path: str) -> None:
    """Render a DOCX as a plain PDF for browser preview (formatting not preserved)."""
    import docx as docx_lib
    from fpdf import FPDF

    doc = docx_lib.Document(docx_path)
    paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]

    pdf = FPDF()
    pdf.set_margins(20, 20, 20)
    pdf.add_page()
    if title:
        pdf.set_font("Helvetica", "B", 13)
        pdf.multi_cell(0, 8, title)
        pdf.ln(4)
    pdf.set_font("Helvetica", "", 11)
    for para in paragraphs:
        pdf.multi_cell(0, 6, para)
        pdf.ln(2)
    pdf.output(output_path)


def get_contract_text(contract: Contract) -> dict:
    import os
    from app.services import ner_service
    from fastapi import HTTPException

    abs_path = resolve_path(contract.file_path) if contract.file_path else ""
    if not abs_path or not os.path.exists(abs_path):
        raise HTTPException(status_code=404, detail="File not found on server")
    try:
        full_text, _ = ner_service.extract_text(abs_path)
    except Exception:
        raise HTTPException(status_code=500, detail="Text extraction failed")
    return {"text": full_text, "file_type": contract.file_type}
