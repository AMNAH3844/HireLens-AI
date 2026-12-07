"""AC-02: supported files are accepted; unsupported / unreadable files are clearly flagged."""
import pytest

from app.services.resume_parser import UploadRejected, parse_resume, validate_upload, safe_filename


def _read(resumes, name):
    return (resumes / name).read_bytes()


def test_docx_text_extracted(resumes):
    data = _read(resumes, "ayesha_khan_strong_backend.docx")
    ext = validate_upload("ayesha.docx", data, 5)
    parsed = parse_resume(data, ext)
    assert parsed.ok and "FastAPI" in parsed.text and "ayesha.khan@example.com" in parsed.text


def test_scanned_pdf_flagged_for_manual_review(resumes):
    data = _read(resumes, "omar_scanned_image_only.pdf")
    parsed = parse_resume(data, validate_upload("x.pdf", data, 5))
    assert not parsed.ok and "scanned" in parsed.failure_reason.lower()


def test_password_protected_pdf_flagged(resumes):
    data = _read(resumes, "pat_password_protected.pdf")
    parsed = parse_resume(data, validate_upload("x.pdf", data, 5))
    assert not parsed.ok and "password" in parsed.failure_reason.lower()


def test_fake_pdf_rejected(resumes):
    with pytest.raises(UploadRejected, match="not a real PDF"):
        validate_upload("cv.pdf", _read(resumes, "not_a_real_pdf.pdf"), 5)


@pytest.mark.parametrize("name", ["cv.exe", "cv.txt", "cv", "cv.doc"])
def test_unsupported_types_rejected(name):
    with pytest.raises(UploadRejected, match="Unsupported"):
        validate_upload(name, b"data", 5)


def test_empty_and_oversized_rejected():
    with pytest.raises(UploadRejected, match="empty"):
        validate_upload("a.pdf", b"", 5)
    with pytest.raises(UploadRejected, match="larger"):
        validate_upload("a.pdf", b"%PDF-" + b"0" * (2 * 1024 * 1024), 1)


def test_safe_filename_strips_paths_and_odd_chars():
    assert safe_filename("../../etc/pass wd?.pdf") == "pass_wd_.pdf"
