"""
Contract versioning service.

HTML is the canonical editable source. PDFs are treated as immutable inputs and
regenerated artifacts.
"""

import re
import uuid
from html import escape
from html.parser import HTMLParser
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.contract import Contract
from app.models.version import ContractChange, ContractVersion
from app.services import audit_service


def _upload_dir() -> Path:
    from app.core.config import settings

    p = Path(settings.UPLOAD_DIR).resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
    return slug or "block"


def _paragraphs_from_text(text: str) -> list[str]:
    normalised = re.sub(r"\r\n?", "\n", text or "")
    paragraphs = [p.strip() for p in re.split(r"\n{2,}", normalised) if p.strip()]
    if paragraphs:
        return paragraphs
    return [line.strip() for line in normalised.splitlines() if line.strip()]


def text_to_html(text: str) -> str:
    paragraphs = _paragraphs_from_text(text)
    seen: dict[str, int] = {}
    blocks: list[str] = []

    for idx, para in enumerate(paragraphs, start=1):
        match = re.match(r"^\s*([^:\n]{2,80}):\s*(.+)$", para, flags=re.DOTALL)
        if match:
            label = match.group(1).strip()
            body = match.group(2).strip()
            base = _slugify(label)
            seen[base] = seen.get(base, 0) + 1
            field_path = base if seen[base] == 1 else f"{base}_{seen[base]}"
            blocks.append(
                f'<p data-field-path="{field_path}"><b>{escape(label)}:</b> {escape(body)}</p>'
            )
        else:
            blocks.append(f'<p data-field-path="block_{idx}">{escape(para)}</p>')

    return "\n".join(blocks)


class _ContractHtmlParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.blocks: list[dict[str, str]] = []
        self._field_path: str | None = None
        self._chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag == "p":
            attrs_dict = dict(attrs)
            self._field_path = attrs_dict.get("data-field-path", "block")
            self._chunks = []

    def handle_data(self, data: str) -> None:
        if self._field_path is not None:
            self._chunks.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "p" and self._field_path is not None:
            self.blocks.append(
                {"field_path": self._field_path, "text": "".join(self._chunks).strip()}
            )
            self._field_path = None
            self._chunks = []


def _html_to_blocks(html: str) -> list[dict[str, str]]:
    parser = _ContractHtmlParser()
    parser.feed(html or "")
    return parser.blocks


def _blocks_to_html(blocks: list[dict[str, str]]) -> str:
    return "\n".join(
        f'<p data-field-path="{escape(block["field_path"], quote=True)}">{escape(block["text"])}</p>'
        for block in blocks
    )


def extract_text_from_contract(contract: Contract) -> str:
    from app.services import contract_service, ner_service

    abs_path = contract_service.resolve_path(contract.original_pdf_url or contract.file_path) if contract.file_path else ""
    if not abs_path:
        raise ValueError("Contract has no file path")
    full_text, _ = ner_service.extract_text(abs_path)
    return full_text.strip()


def get_version(db: Session, contract_id: int, version_number: int) -> ContractVersion | None:
    return (
        db.query(ContractVersion)
        .filter(
            ContractVersion.contract_id == contract_id,
            ContractVersion.version_number == version_number,
        )
        .first()
    )


def get_current_version(db: Session, contract: Contract) -> ContractVersion | None:
    if contract.current_version_id:
        return db.query(ContractVersion).filter(ContractVersion.id == contract.current_version_id).first()
    return (
        db.query(ContractVersion)
        .filter(ContractVersion.contract_id == contract.id)
        .order_by(ContractVersion.version_number.desc())
        .first()
    )


def list_versions(db: Session, contract_id: int) -> list[ContractVersion]:
    return (
        db.query(ContractVersion)
        .filter(ContractVersion.contract_id == contract_id)
        .order_by(ContractVersion.version_number)
        .all()
    )


def ensure_initial_version(
    db: Session,
    contract: Contract,
    user_id: int | None,
    text_override: str | None = None,
) -> ContractVersion:
    existing = get_current_version(db, contract)
    if existing:
        return existing

    # Use the supplied text directly when available (avoids PDF extraction round-trip
    # that fragments wrapped lines into many tiny paragraph blocks).
    html = text_to_html(text_override) if text_override else text_to_html(extract_text_from_contract(contract))
    v1 = ContractVersion(
        contract_id=contract.id,
        version_number=1,
        content=html,
        status="draft",
        created_by=user_id,
    )
    db.add(v1)
    db.flush()
    contract.current_version_id = v1.id
    if not contract.original_pdf_url and contract.file_type == "pdf":
        contract.original_pdf_url = contract.file_path
    audit_service.log(
        db,
        entity_type="contract",
        entity_id=contract.id,
        action="version_created",
        user_id=user_id,
        new_value={"version_id": v1.id, "version_number": 1, "status": "draft"},
    )
    db.flush()
    return v1


def _get_review_version(db: Session, contract: Contract) -> ContractVersion | None:
    return (
        db.query(ContractVersion)
        .filter(ContractVersion.contract_id == contract.id, ContractVersion.status == "review")
        .order_by(ContractVersion.version_number.desc())
        .first()
    )


def _next_version_number(db: Session, contract_id: int) -> int:
    latest = (
        db.query(ContractVersion)
        .filter(ContractVersion.contract_id == contract_id)
        .order_by(ContractVersion.version_number.desc())
        .first()
    )
    return (latest.version_number if latest else 0) + 1


def create_review_version(db: Session, contract: Contract, user_id: int) -> ContractVersion:
    review = _get_review_version(db, contract)
    if review:
        return review

    current = ensure_initial_version(db, contract, user_id)
    review = ContractVersion(
        contract_id=contract.id,
        version_number=_next_version_number(db, contract.id),
        content=current.content,
        status="review",
        created_by=user_id,
    )
    db.add(review)
    db.flush()
    audit_service.log(
        db,
        entity_type="contract",
        entity_id=contract.id,
        action="review_version_created",
        user_id=user_id,
        new_value={"version_id": review.id, "version_number": review.version_number},
    )
    db.flush()
    return review


def propose_change(
    db: Session,
    contract: Contract,
    *,
    field_path: str,
    original_text: str,
    proposed_text: str,
    user_id: int,
) -> ContractChange:
    if not field_path.strip():
        raise HTTPException(status_code=422, detail="field_path is required")
    if original_text == proposed_text:
        raise HTTPException(status_code=422, detail="proposed_text must differ from original_text")

    review = create_review_version(db, contract, user_id)
    change = ContractChange(
        version_id=review.id,
        field_path=field_path.strip(),
        original_text=original_text,
        proposed_text=proposed_text,
        status="pending",
        created_by=user_id,
    )
    db.add(change)
    db.flush()
    audit_service.log(
        db,
        entity_type="contract",
        entity_id=contract.id,
        action="change_proposed",
        user_id=user_id,
        new_value={"change_id": change.id, "version_id": review.id, "field_path": change.field_path},
    )
    db.commit()
    db.refresh(change)
    return change


def get_changes(db: Session, contract_id: int) -> list[ContractChange]:
    review = (
        db.query(ContractVersion)
        .filter(ContractVersion.contract_id == contract_id, ContractVersion.status == "review")
        .order_by(ContractVersion.version_number.desc())
        .first()
    )
    if not review:
        return []
    return (
        db.query(ContractChange)
        .filter(ContractChange.version_id == review.id)
        .order_by(ContractChange.created_at, ContractChange.id)
        .all()
    )


def update_change_status(
    db: Session,
    contract_id: int,
    change_id: int,
    new_status: str,
) -> ContractChange:
    change = (
        db.query(ContractChange)
        .join(ContractVersion, ContractVersion.id == ContractChange.version_id)
        .filter(
            ContractChange.id == change_id,
            ContractVersion.contract_id == contract_id,
        )
        .first()
    )
    if not change:
        raise HTTPException(status_code=404, detail="Change not found")
    if new_status not in ("pending", "accepted", "rejected"):
        raise HTTPException(status_code=422, detail="status must be pending, accepted, or rejected")
    change.status = new_status
    db.commit()
    db.refresh(change)
    return change


def _apply_rejections(db: Session, review: ContractVersion) -> str:
    """
    Return review-version HTML with rejected changes reverted to their v1 text.
    Accepted and pending changes remain as the reviewer wrote them.
    """
    rejected = (
        db.query(ContractChange)
        .filter(
            ContractChange.version_id == review.id,
            ContractChange.status == "rejected",
        )
        .all()
    )
    if not rejected:
        return review.content

    blocks = _html_to_blocks(review.content)
    by_path = {b["field_path"]: b for b in blocks}
    for change in rejected:
        block = by_path.get(change.field_path)
        if block:
            block["text"] = change.original_text  # revert to v1 text (empty string = insertion removed)
    blocks = [b for b in blocks if b["text"].strip()]
    return _blocks_to_html(blocks)


def approve_review_version(db: Session, contract: Contract, user_id: int) -> ContractVersion:
    review = _get_review_version(db, contract)
    if not review:
        raise HTTPException(status_code=404, detail="No review version found")

    merged_html = _apply_rejections(db, review)

    approved = ContractVersion(
        contract_id=contract.id,
        version_number=_next_version_number(db, contract.id),
        content=merged_html,
        status="approved",
        created_by=user_id,
    )
    db.add(approved)
    db.flush()
    contract.current_version_id = approved.id
    audit_service.log(
        db,
        entity_type="contract",
        entity_id=contract.id,
        action="review_changes_approved",
        user_id=user_id,
        new_value={"version_id": approved.id, "version_number": approved.version_number},
    )
    db.commit()
    db.refresh(approved)
    return approved


def build_final_content(db: Session, contract: Contract) -> str:
    # Priority 1: admin has explicitly merged → use approved version
    approved = (
        db.query(ContractVersion)
        .filter(ContractVersion.contract_id == contract.id, ContractVersion.status == "approved")
        .order_by(ContractVersion.version_number.desc())
        .first()
    )
    if approved:
        return approved.content

    # Priority 2: reviewer has saved → use review version with rejections reverted
    review = _get_review_version(db, contract)
    if review:
        return _apply_rejections(db, review)

    # Priority 3: fallback to v1 (original extracted text)
    current = get_current_version(db, contract)
    if not current:
        current = ensure_initial_version(db, contract, None)
        db.commit()
        db.refresh(current)
    return current.content


def _resolve_original_pdf_path(contract: Contract) -> str | None:
    from app.services import contract_service
    if contract.original_pdf_url:
        p = contract_service.resolve_path(contract.original_pdf_url)
        if Path(p).exists():
            return p
    if contract.file_type == "pdf" and contract.file_path:
        p = contract_service.resolve_path(contract.file_path)
        if Path(p).exists():
            return p
    return None


def _compute_line_changes(orig: str, prop: str) -> list[tuple[str, str]]:
    """
    Return ordered list of (old_line, new_line) pairs for each changed line.
    Blank old_line means pure insertion; blank new_line means deletion.
    """
    import difflib

    orig_lines = orig.split("\n")
    prop_lines = prop.split("\n")
    result: list[tuple[str, str]] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
        None, orig_lines, prop_lines, autojunk=False
    ).get_opcodes():
        if tag == "equal":
            continue
        n = min(i2 - i1, j2 - j1)
        for k in range(n):
            result.append((orig_lines[i1 + k].strip(), prop_lines[j1 + k].strip()))
        for k in range(n, i2 - i1):   # extra deletions
            result.append((orig_lines[i1 + k].strip(), ""))
        for k in range(n, j2 - j1):   # extra insertions
            result.append(("", prop_lines[j1 + k].strip()))
    return result


def _apply_changes_to_original_pdf(original_path: str, changes: list) -> bytes:
    """
    Overlay accepted text changes onto the original PDF using PyMuPDF.

    Uses insert_textbox (wraps within rect) instead of insert_text (point-based,
    overflows on longer replacements). Erase rect extends to the page right margin
    so white-out covers any overflow area too.
    """
    import fitz
    from collections import defaultdict

    doc = fitz.open(original_path)

    for change in changes:
        orig = (change.original_text or "").strip()
        prop = (change.proposed_text or "").strip()
        if not orig or orig == prop:
            continue

        line_pairs = _compute_line_changes(orig, prop)
        if not line_pairs:
            continue

        old_to_new: dict[str, list[str]] = defaultdict(list)
        for old_line, new_line in line_pairs:
            if old_line:
                old_to_new[old_line].append(new_line)

        for page in doc:
            replacements: list[tuple] = []
            page_right = page.rect.width - 28  # respect right margin

            for old_line, new_lines in old_to_new.items():
                hits = page.search_for(old_line, quads=False)
                for idx, rect in enumerate(hits):
                    new_text = new_lines[idx] if idx < len(new_lines) else new_lines[-1]

                    clip = fitz.Rect(rect.x0 - 2, rect.y0 - 2, rect.x1 + 4, rect.y1 + 4)
                    spans = [
                        s
                        for b in page.get_text("dict", clip=clip).get("blocks", [])
                        for ln in b.get("lines", [])
                        for s in ln.get("spans", [])
                    ]
                    font_size = spans[0]["size"] if spans else 10.5
                    ci = spans[0].get("color", 0) if spans else 0
                    rgb = (
                        ((ci >> 16) & 0xFF) / 255,
                        ((ci >> 8) & 0xFF) / 255,
                        (ci & 0xFF) / 255,
                    )
                    line_height = rect.y1 - rect.y0
                    # Erase full width to page margin — covers any original overflow
                    erase = fitz.Rect(rect.x0 - 1, rect.y0 - 1, page_right + 1, rect.y1 + 2)
                    # Insert rect: same left edge, full width, extra height for wrapping
                    insert_rect = fitz.Rect(rect.x0, rect.y0, page_right, rect.y0 + line_height * 6)
                    replacements.append((erase, insert_rect, new_text, font_size, rgb))

            if not replacements:
                continue

            # Erase old text atomically
            for erase, _, _, _, _ in replacements:
                page.draw_rect(erase, color=(1, 1, 1), fill=(1, 1, 1))

            # Insert new text with wrapping via insert_textbox
            for _, insert_rect, new_text, font_size, rgb in replacements:
                if new_text:
                    page.insert_textbox(
                        insert_rect,
                        new_text,
                        fontsize=font_size,
                        color=rgb,
                        align=0,  # left-align
                    )

    data = doc.tobytes(garbage=4, deflate=True)
    doc.close()
    return bytes(data)


def generate_final_pdf(db: Session, contract: Contract) -> bytes:
    title = contract.title or contract.original_filename or "Contract"

    has_review = _get_review_version(db, contract) is not None
    has_approved = (
        db.query(ContractVersion)
        .filter(ContractVersion.contract_id == contract.id, ContractVersion.status == "approved")
        .first()
    ) is not None

    # No reviewer edits → serve the original file unchanged
    if not has_review and not has_approved:
        orig = _resolve_original_pdf_path(contract)
        if orig:
            return Path(orig).read_bytes()
        return _html_to_pdf_bytes(title, build_final_content(db, contract))

    # Template-created contracts: fpdf2 clean render is already well-formatted
    if contract.template_id is not None:
        return _html_to_pdf_bytes(title, build_final_content(db, contract))

    # Uploaded PDFs: overlay accepted changes onto the original to preserve formatting.
    # Falls back to fpdf2 if the original file is missing or PyMuPDF fails.
    orig_path = _resolve_original_pdf_path(contract)
    if orig_path:
        review = _get_review_version(db, contract)
        if review:
            accepted = (
                db.query(ContractChange)
                .filter(
                    ContractChange.version_id == review.id,
                    ContractChange.status == "accepted",
                )
                .all()
            )
            if accepted:
                try:
                    return _apply_changes_to_original_pdf(orig_path, accepted)
                except Exception:
                    pass  # fall through to fpdf2
        # Review exists but no accepted changes yet — serve the unmodified original
        return Path(orig_path).read_bytes()

    return _html_to_pdf_bytes(title, build_final_content(db, contract))


def generate_final_pdf_path(db: Session, contract: Contract) -> str:
    version = get_current_version(db, contract)
    if not version:
        version = ensure_initial_version(db, contract, None)
        db.commit()
        db.refresh(version)

    pdf_bytes = generate_final_pdf(db, contract)
    out_path = str(_upload_dir() / f"{uuid.uuid4().hex}_final_v{version.version_number}.pdf")
    with open(out_path, "wb") as f:
        f.write(pdf_bytes)

    version.rendered_pdf_path = out_path
    db.commit()
    db.refresh(version)
    return out_path


def save_review_snapshot(
    db: Session,
    contract: Contract,
    reviewed_text: str,
    user_id: int,
) -> None:
    """
    Bridge for the textarea-based reviewer flow.

    When the reviewer saves their full edited text, this function:
    1. Ensures v1 (original HTML) exists
    2. Converts the reviewer's text to HTML blocks
    3. Diffs v1 blocks vs reviewed blocks → creates ContractChange entries
    4. Old pending changes on the review version are replaced
    """
    import difflib

    v1 = ensure_initial_version(db, contract, user_id)
    review = create_review_version(db, contract, user_id)

    # Replace the review version's content with the reviewer's text as HTML
    reviewed_html = text_to_html(reviewed_text)
    review.content = reviewed_html

    # Remove old pending changes so each save is a fresh diff
    db.query(ContractChange).filter(
        ContractChange.version_id == review.id,
        ContractChange.status == "pending",
    ).delete()
    db.flush()

    # Diff original blocks vs reviewed blocks
    original_blocks = _html_to_blocks(v1.content)
    reviewed_blocks = _html_to_blocks(reviewed_html)

    orig_texts = [b["text"] for b in original_blocks]
    rev_texts = [b["text"] for b in reviewed_blocks]
    orig_paths = [b["field_path"] for b in original_blocks]
    rev_paths = [b["field_path"] for b in reviewed_blocks]

    matcher = difflib.SequenceMatcher(None, orig_texts, rev_texts, autojunk=False)

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue

        if tag in ("replace", "delete"):
            for k in range(i1, i2):
                orig_text = orig_texts[k]
                rev_idx = j1 + (k - i1)
                prop_text = rev_texts[rev_idx] if tag == "replace" and rev_idx < j2 else ""
                field_path = orig_paths[k]
                if orig_text != prop_text:
                    db.add(ContractChange(
                        version_id=review.id,
                        field_path=field_path,
                        original_text=orig_text,
                        proposed_text=prop_text,
                        status="pending",
                        created_by=user_id,
                    ))

        elif tag == "insert":
            for m in range(j1, j2):
                fp = rev_paths[m] if m < len(rev_paths) else f"insert_{m}"
                db.add(ContractChange(
                    version_id=review.id,
                    field_path=fp,
                    original_text="",
                    proposed_text=rev_texts[m],
                    status="pending",
                    created_by=user_id,
                ))

    db.flush()


def _is_heading(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    # Short ALL-CAPS line, or short line ending with colon, or numbered section header
    if stripped == stripped.upper() and len(stripped) <= 120 and not stripped.endswith("."):
        return True
    if re.match(r"^\d+[\.\)]\s+\S", stripped) and len(stripped) <= 100:
        return True
    if stripped.endswith(":") and len(stripped) <= 80 and "\n" not in stripped:
        return True
    return False


def _html_to_pdf_bytes(title: str, html: str) -> bytes:
    from fpdf import FPDF

    blocks = _html_to_blocks(html)
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.set_margins(25, 25, 25)
    pdf.add_page()

    # Title
    pdf.set_font("Helvetica", "B", 16)
    effective_width = pdf.w - pdf.l_margin - pdf.r_margin
    pdf.multi_cell(effective_width, 9, title or "Contract", align="C")
    pdf.ln(6)

    # Divider line
    pdf.set_draw_color(180, 180, 180)
    pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
    pdf.ln(6)

    for block in blocks:
        text = block["text"].strip()
        if not text:
            continue

        if _is_heading(text):
            pdf.ln(3)
            pdf.set_font("Helvetica", "B", 11)
            pdf.multi_cell(effective_width, 6, text)
            pdf.ln(2)
        else:
            pdf.set_font("Helvetica", "", 10.5)
            pdf.multi_cell(effective_width, 5.5, text)
            pdf.ln(3)

    # Page numbers
    total_pages = pdf.page
    for i in range(1, total_pages + 1):
        pdf.page = i
        pdf.set_y(-15)
        pdf.set_font("Helvetica", "", 8)
        pdf.set_text_color(150, 150, 150)
        pdf.cell(0, 5, f"Page {i} of {total_pages}", align="C")

    data = pdf.output()
    if isinstance(data, bytearray):
        return bytes(data)
    if isinstance(data, str):
        return data.encode("latin-1")
    return data
