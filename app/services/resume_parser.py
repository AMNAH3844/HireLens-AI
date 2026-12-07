"""Resume intake: validate and extract text from PDF / DOCX (FR-02). No resume text is logged."""
import hashlib
import io
import re
from dataclasses import dataclass, field

MIN_TEXT_CHARS = 150  # below this we assume a scanned / empty file

ALLOWED_EXTENSIONS = {".pdf", ".docx"}


class UploadRejected(ValueError):
    """The file must not be stored (wrong type, too large, fake extension, empty)."""


@dataclass
class ParsedResume:
    ok: bool
    text: str = ""
    warnings: list[str] = field(default_factory=list)
    failure_reason: str | None = None


def sha256_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_filename(name: str) -> str:
    base = re.split(r"[\\/]", name)[-1]
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._") or "resume"
    return base[:80]


def validate_upload(filename: str, data: bytes, max_mb: int) -> str:
    """Return the extension if acceptable, otherwise raise UploadRejected with a clear message."""
    ext = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise UploadRejected(f"Unsupported file type '{ext or 'none'}'. Upload PDF or DOCX.")
    if not data:
        raise UploadRejected("The file is empty.")
    if len(data) > max_mb * 1024 * 1024:
        raise UploadRejected(f"File is larger than {max_mb} MB.")
    if ext == ".pdf" and not data.lstrip()[:5] == b"%PDF-":
        raise UploadRejected("The file is named .pdf but is not a real PDF.")
    if ext == ".docx" and data[:2] != b"PK":
        raise UploadRejected("The file is named .docx but is not a real Word document.")
    return ext


def _clean(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _parse_pdf(data: bytes) -> ParsedResume:
    import pdfplumber

    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            pages = [(p.extract_text() or "") for p in pdf.pages]
    except Exception as exc:  # corrupt, encrypted, unsupported ...
        name = type(exc).__name__
        inner = " ".join([repr(exc)] + [type(a).__name__ for a in getattr(exc, "args", ())])
        if "password" in inner.lower() or "encrypt" in inner.lower():
            return ParsedResume(False, failure_reason="The PDF is password-protected.")
        return ParsedResume(False, failure_reason=f"The PDF could not be read ({name}).")
    return ParsedResume(True, text=_clean("\n".join(pages)))


def _parse_docx(data: bytes) -> ParsedResume:
    import docx

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        return ParsedResume(False, failure_reason=f"The Word file could not be read ({type(exc).__name__}).")
    lines = [p.text for p in document.paragraphs]
    for table in document.tables:  # many resumes use tables for layout
        for row in table.rows:
            seen = set()
            for cell in row.cells:
                if id(cell._tc) not in seen:
                    seen.add(id(cell._tc))
                    lines.append(cell.text)
    return ParsedResume(True, text=_clean("\n".join(lines)))


def parse_resume(data: bytes, ext: str) -> ParsedResume:
    result = _parse_pdf(data) if ext == ".pdf" else _parse_docx(data)
    if not result.ok:
        return result
    if len(result.text) < MIN_TEXT_CHARS:
        return ParsedResume(
            False,
            text=result.text,
            failure_reason="Very little text could be extracted - this may be a scanned or image-only resume (OCR needed).",
        )
    return result
