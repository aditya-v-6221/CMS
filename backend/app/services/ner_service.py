"""
NER extraction service — document parsing + BM25 pre-filtering + regex.

Parsing layer:
  .pdf            → PyMuPDF (with Tesseract OCR fallback for scanned PDFs)
  .docx / .doc    → python-docx (paragraphs + tables)
  .png/.jpg/etc.  → Tesseract OCR via Pillow

BM25 layer:
  For each field, BM25 ranks document paragraphs by relevance to field-specific
  query terms. Regex then runs only on the top-3 most relevant chunks — reducing
  false positives and cross-field contamination.

Extracts: title, counterparty_name, governing_law, department, effective_date, expiry_date
Intentionally excluded: contract_type, jurisdiction (remain manual dropdowns)

All extractors return None on failure; extract_entities() never raises.
System requirement: `brew install tesseract` (macOS) or `apt install tesseract-ocr` (Linux)
"""

import re
from datetime import date, timedelta
from pathlib import Path

# ── Optional BM25 (degrades gracefully if not installed) ──────────────────────

try:
    from rank_bm25 import BM25Okapi as _BM25Okapi
    _HAS_BM25 = True
except ImportError:
    _HAS_BM25 = False

# ── Module-level constants ────────────────────────────────────────────────────

_ENTITY_SUFFIX = r"(?:Inc\.|Ltd\.|Limited|GmbH|Corp\.|Corporation|LLC|LLP|Pvt\.|Private|PLC|AG|SA|SAS|BV|NV)"

_TITLE_KEYWORDS = {
    "AGREEMENT", "CONTRACT", "NDA", "DISCLOSURE", "SERVICES",
    "EMPLOYMENT", "PARTNERSHIP", "VENDOR", "STATEMENT", "LEVEL",
    "MSA", "SLA", "SOW", "MOU", "AMENDMENT", "ADDENDUM",
    "PURCHASE", "LICENSE", "CONSULTING", "MASTER", "SERVICE", "LETTER",
}

_DEPT_NAMES = (
    r"(?:Legal|Finance|Financial|HR|Human\s+Resources|Human\s+Resource|Sales|"
    r"Procurement|Purchasing|Operations|Compliance|Engineering|Technology|"
    r"Information\s+Technology|IT|Marketing|Product|Research|R&D|"
    r"Research\s+and\s+Development|Supply\s+Chain|Facilities|"
    r"Administration|Admin|Corporate|Business\s+Development|BD|"
    r"Strategy|Risk|Audit|Treasury|Accounting)"
)

_WORD_TO_NUM = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "twenty": 20, "twenty-four": 24, "twenty four": 24,
    "thirty": 30, "thirty-six": 36, "thirty six": 36,
    "forty-eight": 48, "forty eight": 48, "sixty": 60,
}

_DATE_FORMATS = [
    "%B %d, %Y",   # January 15, 2025
    "%b %d, %Y",   # Jan 15, 2025
    "%B %d %Y",    # January 15 2025
    "%d %B %Y",    # 15 January 2025
    "%m/%d/%Y",    # 01/15/2025
    "%d/%m/%Y",    # 15/01/2025
    "%Y-%m-%d",    # 2025-01-15
    "%d-%m-%Y",    # 15-01-2025
    "%B, %Y",      # January, 2025
]


# ── Document parsing layer ────────────────────────────────────────────────────

def _parse_pdf(file_path: str) -> tuple[str, str]:
    """PyMuPDF primary, pdfplumber fallback, Tesseract OCR fallback for scanned PDFs."""
    pages = []

    # Primary: PyMuPDF
    try:
        import fitz
        doc = fitz.open(file_path)
        pages = [page.get_text() for page in doc]
        doc.close()
    except Exception:
        pass

    # Fallback: pdfplumber (handles some PDFs PyMuPDF rejects)
    if not any(p.strip() for p in pages):
        try:
            import pdfplumber
            with pdfplumber.open(file_path) as pdf:
                pages = [p.extract_text() or "" for p in pdf.pages]
        except Exception:
            pass

    full_text = "\n".join(pages)

    # If still no text, attempt OCR (scanned PDF)
    if len(full_text.strip()) < 100:
        try:
            import fitz, pytesseract, io
            from PIL import Image
            doc = fitz.open(file_path)
            ocr_pages = []
            for page in doc:
                pix = page.get_pixmap(dpi=200)
                img = Image.open(io.BytesIO(pix.tobytes("png")))
                ocr_pages.append(pytesseract.image_to_string(img))
            doc.close()
            if any(p.strip() for p in ocr_pages):
                pages = ocr_pages
                full_text = "\n".join(pages)
        except Exception:
            pass

    if not full_text.strip():
        raise ValueError("Could not extract any text from PDF — file may be corrupt or an unsupported stub.")

    first_page = pages[0] if pages else ""
    return full_text, first_page


def _parse_docx(file_path: str) -> tuple[str, str]:
    """python-docx: extract paragraphs + table cells."""
    import docx
    doc = docx.Document(file_path)

    para_texts = [p.text for p in doc.paragraphs if p.text.strip()]
    table_texts = []
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                if cell.text.strip():
                    table_texts.append(cell.text.strip())

    full_text = "\n".join(para_texts + table_texts)
    first_page = full_text[:500]
    return full_text, first_page


def _parse_image(file_path: str) -> tuple[str, str]:
    """Tesseract OCR on image files."""
    import pytesseract
    from PIL import Image
    img = Image.open(file_path)
    text = pytesseract.image_to_string(img)
    return text, text[:500]


def extract_text(file_path: str) -> tuple[str, str]:
    """
    Route to the correct parser based on file extension.
    Returns (full_text, first_page_text).
    Raises ValueError for unsupported types (caught by extract_entities).
    """
    suffix = Path(file_path).suffix.lower()
    if suffix == ".pdf":
        return _parse_pdf(file_path)
    elif suffix in (".docx", ".doc"):
        return _parse_docx(file_path)
    elif suffix in (".png", ".jpg", ".jpeg", ".tiff", ".bmp"):
        return _parse_image(file_path)
    else:
        raise ValueError(f"Unsupported file type: {suffix}")


# ── BM25 helpers ──────────────────────────────────────────────────────────────

def _make_chunks(text: str) -> list[str]:
    """Split text into paragraphs, filter noise (< 20 chars)."""
    return [c.strip() for c in re.split(r'\n{2,}', text) if len(c.strip()) >= 20]


def _bm25_top_chunks(chunks: list[str], query_terms: list[str], top_n: int = 3) -> list[str]:
    """
    Return the top-N most relevant chunks for the given query terms.
    Falls back to all chunks if BM25 unavailable or all scores are zero.
    """
    if not _HAS_BM25 or not chunks:
        return chunks
    tokenised = [re.split(r'\W+', c.lower()) for c in chunks]
    bm25 = _BM25Okapi(tokenised)
    scores = bm25.get_scores(query_terms)
    ranked = sorted(zip(scores, chunks), reverse=True)
    top = [c for s, c in ranked[:top_n] if s > 0]
    return top if top else chunks


# ── Main entry point ──────────────────────────────────────────────────────────

def extract_entities(file_path: str) -> dict:
    """
    Main entry point. Returns a dict with any subset of the 6 extractable fields.
    Never raises — returns {} on any error.
    """
    try:
        text, first_page_text = extract_text(file_path)
    except Exception:
        return {}

    try:
        chunks = _make_chunks(text)
        effective = _extract_date(text, chunks, kind="effective")
        result = {
            "title":             _extract_title(text, first_page_text),
            "counterparty_name": _extract_counterparty(text, chunks),
            "governing_law":     _extract_governing_law(text, chunks),
            "department":        _extract_department(text, chunks),
            "effective_date":    effective,
            "expiry_date":       _extract_date(text, chunks, kind="expiry", effective_date=effective),
        }
        return {k: v for k, v in result.items() if v is not None}
    except Exception:
        return {}


# ── Title ──────────────────────────────────────────────────────────────────────

def _extract_title(text: str, first_page_text: str | None = None) -> str | None:
    def _scan_lines(lines: list[str]) -> str | None:
        for line in lines:
            line = line.strip()
            if not line:
                continue
            # Normalise all-caps run-together words: MASTERSERVICESAGREEMENT
            normalised = re.sub(r'([A-Z])([A-Z][a-z])', r'\1 \2', line)
            upper = normalised.upper()
            words = normalised.split()
            if len(words) >= 2 and any(kw in upper for kw in _TITLE_KEYWORDS):
                clean = re.sub(r"[_\-—]+", " ", normalised).strip(" .,")
                return clean[:200]
        return None

    # Primary: first 20 non-empty lines of first page
    if first_page_text:
        lines = [l for l in first_page_text.splitlines() if l.strip()][:20]
        result = _scan_lines(lines)
        if result:
            return result

    # Fallback: full document scan
    return _scan_lines(text.splitlines())


# ── Counterparty name ──────────────────────────────────────────────────────────

def _extract_counterparty(text: str, chunks: list[str] | None = None) -> str | None:
    _QUERY = ["between", "party", "parties", "client", "vendor", "counterparty",
              "receiving", "provider", "supplier", "customer", "hereinafter"]
    search_text = "\n\n".join(_bm25_top_chunks(chunks, _QUERY) if chunks else [text])

    _STRIP_SUFFIXES = re.compile(
        r'\s*(?:,\s*)?(?:a company|incorporated|having its|hereinafter|with its principal|'
        r'registered office|a corporation|an entity|authorised signatory|authorized signatory|'
        r'signature[:\s]|date of execution|date:).*', re.IGNORECASE
    )

    # Pattern 1: explicit label
    m = re.search(
        r"(?:Receiving\s+Party|Client|Counterparty|Customer|Vendor|Provider|Partner|"
        r"Supplier|Party\s+[B2]|Consultant|Licensor|Licensee|Seller|Buyer|"
        r"Contractor|Borrower|Lender)\s*:\s*([A-Z][^,\n]{3,100})",
        search_text,
    )
    if m:
        val = _STRIP_SUFFIXES.sub("", m.group(1)).strip().rstrip(",.")
        if len(val) > 3:
            return val[:150]

    # Pattern 2: "by and between X and Y" — no DOTALL, stops at newline
    m = re.search(
        r"by\s+and\s+between\s+([^\n]{5,150}?)\s+(?:\([^)]+\)\s*)?(?:,\s*)?and\s+([^\n]{5,150}?)\s*(?:\(|,|\n)",
        search_text,
    )
    if m:
        val = _STRIP_SUFFIXES.sub("", m.group(2)).strip().rstrip(",.")
        if len(val) > 3:
            return val[:150]

    # Pattern 3: entity suffix near "between"
    m = re.search(
        r"between\s+([A-Z][A-Za-z\s&,\.]+?" + _ENTITY_SUFFIX + r")",
        search_text,
    )
    if m:
        return m.group(1).strip()[:150]

    # Pattern 4: "hereinafter referred to as 'Vendor'" — extract preceding entity
    m = re.search(
        r"([A-Z][A-Za-z\s&,\.]+?" + _ENTITY_SUFFIX + r")[^.]{0,80}"
        r"hereinafter\s+(?:referred\s+to\s+as\s+)?[\"']?(?:the\s+)?"
        r"(?:Client|Vendor|Supplier|Partner|Counterparty|Customer|Provider)",
        search_text,
    )
    if m:
        return m.group(1).strip()[:150]

    return None


# ── Governing law ──────────────────────────────────────────────────────────────

def _extract_governing_law(text: str, chunks: list[str] | None = None) -> str | None:
    _QUERY = ["governed", "governing", "law", "laws", "jurisdiction",
              "applicable", "construed", "courts", "state", "subject"]
    search_text = "\n\n".join(_bm25_top_chunks(chunks, _QUERY) if chunks else [text])

    patterns = [
        r"governed\s+by\s+(?:the\s+)?laws\s+of\s+([^.\n]{5,80})",
        r"laws\s+of\s+the\s+State\s+of\s+([^.\n]{3,60})",
        r"subject\s+to\s+(?:the\s+)?(?:applicable\s+)?laws\s+of\s+([^.\n]{3,60})",
        r"construed\s+(?:in\s+accordance\s+)?(?:with\s+)?(?:the\s+)?laws\s+of\s+([^.\n]{5,80})",
        r"applicable\s+laws\s+of\s+([^.\n]{3,60})",
        r"governing\s+law[:\s]+([^.\n]{5,80})",
        r"courts?\s+of\s+(?:the\s+)?([A-Z][a-zA-Z\s]+?)(?:\s+shall|,|\.)",
        r"exclusive\s+jurisdiction\s+of\s+(?:the\s+)?courts?\s+(?:of\s+)?([A-Z][a-zA-Z\s]+?)(?:\s+shall|,|\.)",
    ]
    # Truncate at boilerplate joiners before validation
    _GOVERNING_LAW_STOP = re.compile(
        r'\s*(?:,\s*)?(?:without regard|without reference|including but not|'
        r'as amended|specifically the|and applicable|shall apply|hereinafter).*',
        re.IGNORECASE
    )

    for pat in patterns:
        m = re.search(pat, search_text, re.IGNORECASE)
        if m:
            val = _GOVERNING_LAW_STOP.sub("", m.group(1)).strip().rstrip(".,;)")
            # Reject: too short, starts lowercase, too many commas, or is a full sentence
            if len(val) > 2 and val[0].isupper() and val.count(",") <= 2 and len(val) < 80:
                return val[:120]
    return None


# ── Department ─────────────────────────────────────────────────────────────────

def _extract_department(text: str, chunks: list[str] | None = None) -> str | None:
    _QUERY = ["department", "division", "team", "group", "unit",
              "procurement", "legal", "finance", "hr", "operations", "engineering"]
    search_text = "\n\n".join(_bm25_top_chunks(chunks, _QUERY) if chunks else [text])

    patterns = [
        # Pattern 5: "Department: Legal" label (most specific — run first)
        rf"[Dd]epartment\s*:\s*({_DEPT_NAMES})",
        # Pattern 1: "<dept> Department"
        rf"({_DEPT_NAMES})\s+[Dd]epartment",
        # Pattern 2: "Department of <dept>"
        rf"[Dd]epartment\s+of\s+({_DEPT_NAMES})",
        # Pattern 3: "<dept> Team/Group/Division/Unit"
        rf"({_DEPT_NAMES})\s+(?:[Tt]eam|[Gg]roup|[Dd]ivision|[Uu]nit|[Ff]unction)",
        # Pattern 4: "owned/managed/requested by <dept>"
        rf"(?:owned|managed|requested|initiated|submitted)\s+by\s+(?:the\s+)?({_DEPT_NAMES})",
    ]
    for pat in patterns:
        m = re.search(pat, search_text)
        if m:
            return m.group(1).strip()
    return None


# ── Dates ──────────────────────────────────────────────────────────────────────

def _parse_date(raw: str) -> str | None:
    """Parse a raw date string → ISO YYYY-MM-DD, or None."""
    from datetime import datetime
    raw = re.sub(r'(\d+)(?:st|nd|rd|th)\b', r'\1', raw)  # strip ordinals
    raw = raw.strip().rstrip(".,;)")
    if not raw or len(raw) < 4:
        return None

    # Try strict formats first
    for fmt in _DATE_FORMATS:
        try:
            dt = datetime.strptime(raw.strip(), fmt)
            if 2000 <= dt.year <= 2100:
                return dt.date().isoformat()
        except ValueError:
            continue

    # Fallback: dateutil without fuzzy
    try:
        from dateutil import parser as dateparser
        dt = dateparser.parse(raw, fuzzy=False, dayfirst=False)
        if dt and 2000 <= dt.year <= 2100:
            return dt.date().isoformat()
    except Exception:
        pass

    return None


def _extract_date(
    text: str,
    chunks: list[str] | None = None,
    kind: str = "effective",
    effective_date: str | None = None,
) -> str | None:
    if kind == "effective":
        _QUERY = ["effective", "dated", "entered", "commences", "start",
                  "beginning", "execution", "signed"]
        search_text = "\n\n".join(_bm25_top_chunks(chunks, _QUERY) if chunks else [text])
        patterns = [
            # "effective from/as of DATE" — highest priority (explicit effective date)
            r"effective\s+(?:from|as\s+of|of|date\s+of)\s+([A-Za-z0-9,\s]+?\d{4})",
            r"(?:Effective|Start|Commencement)\s+Date\s*:\s*([A-Za-z0-9,\s]+?\d{4})",
            r"commences?\s+on\s+([A-Za-z0-9,\s]+?\d{4})",
            r"start\s+date[:\s]+([A-Za-z0-9,\s]+?\d{4})",
            # "entered into as of DATE" — signing date, lower priority
            r"entered\s+into\s+as\s+of\s+([A-Za-z0-9,\s]+?\d{4})",
            r"(?:made\s+and\s+)?entered\s+into\s+(?:this|on)\s+([A-Za-z0-9,\s]+?\d{4})",
            r"dated\s+(?:as\s+of\s+)?([A-Za-z0-9,\s]+?\d{4})",
        ]
    else:  # expiry
        _QUERY = ["expires", "expiration", "expiring", "terminates", "termination",
                  "end", "until", "period", "duration", "valid", "term", "months", "years"]
        search_text = "\n\n".join(_bm25_top_chunks(chunks, _QUERY) if chunks else [text])
        patterns = [
            # covers: expires, expire, expiration, expiring
            r"expir(?:es?|ation|ing)\s+(?:date\s+)?(?:on\s+)?([A-Za-z0-9,\s]+?\d{4})",
            r"terminates?\s+on\s+([A-Za-z0-9,\s]+?\d{4})",
            r"(?:valid\s+)?until\s+([A-Za-z0-9,\s]+?\d{4})",
            r"end\s+date[:\s]+([A-Za-z0-9,\s]+?\d{4})",
            r"expires?\s+on\s+([A-Za-z0-9,\s]+?\d{4})",
            r"(?:valid\s+)?through(?:\s+and\s+including)?\s+([A-Za-z0-9,\s]+?\d{4})",
            r"shall\s+remain\s+in\s+(?:full\s+force\s+and\s+)?effect\s+until\s+([A-Za-z0-9,\s]+?\d{4})",
        ]

    for pat in patterns:
        m = re.search(pat, search_text, re.IGNORECASE)
        if m:
            result = _parse_date(m.group(1))
            if result:
                # Cross-validation: expiry must be after effective
                if kind == "expiry" and effective_date and result <= effective_date:
                    continue
                return result

    # Fallback for expiry: "for a period/term of N months/years"
    if kind == "expiry":
        m = re.search(
            r"(?:for\s+(?:an?\s+)?(?:initial\s+)?(?:term|period)\s+of\s+|term\s+of\s+|duration\s+of\s+)"
            r"(?:(\d+)|([a-z\-]+))\s+(?:\(\d+\)\s+)?(months?|years?)",
            search_text, re.IGNORECASE,
        )
        if m:
            raw_n = m.group(1) or m.group(2) or ""
            unit = m.group(3).lower().rstrip("s")
            n = int(raw_n) if raw_n.isdigit() else _WORD_TO_NUM.get(raw_n.lower(), 0)
            if n:
                base = (
                    date.fromisoformat(effective_date)
                    if effective_date
                    else date.today()
                )
                try:
                    exp = base + timedelta(days=30 * n) if unit == "month" else base.replace(year=base.year + n)
                    return exp.isoformat()
                except Exception:
                    pass

    return None
