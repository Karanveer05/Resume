"""HTML -> PDF.

In Docker (Linux) WeasyPrint runs as a Python library. On a Windows laptop the
library can't load its GTK DLLs, so we fall back to the standalone weasyprint.exe
(WEASYPRINT_EXE or .tools/weasyprint.exe) - same engine, same output.
"""
import os
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent


class PdfError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _library():
    try:
        from weasyprint import HTML
    except (ImportError, OSError):
        return None
    return HTML


def _exe():
    for candidate in (os.environ.get("WEASYPRINT_EXE"), _ROOT / ".tools" / "weasyprint.exe"):
        if candidate and Path(candidate).is_file():
            return str(candidate)
    return None


def engine_name():
    if _library():
        return "weasyprint"
    return "weasyprint.exe" if _exe() else None


def html_to_pdf(html, base_url=None):
    HTML = _library()
    if HTML:
        return HTML(string=html, base_url=base_url).write_pdf()

    exe = _exe()
    if not exe:
        raise PdfError("No PDF engine found. Run the app in Docker or install WeasyPrint.")
    with tempfile.TemporaryDirectory() as tmp:
        src, out = Path(tmp) / "resume.html", Path(tmp) / "resume.pdf"
        src.write_text(html, encoding="utf-8")
        cmd = [exe, str(src), str(out)]
        if base_url:
            cmd[1:1] = ["--base-url", base_url]
        result = subprocess.run(cmd, capture_output=True, timeout=120)
        if result.returncode != 0 or not out.exists():
            raise PdfError(result.stderr.decode(errors="replace")[-500:] or "PDF failed")
        return out.read_bytes()
