from io import BytesIO

from pypdf import PdfReader


class PDFParseError(Exception):
    """Raised when a PDF cannot be read or has no extractable text."""


def parse_pdf(data: bytes) -> list[tuple[str, int]]:
    """Extract (text, page_number) pairs from raw PDF bytes.

    Each page's text is normalized: whitespace collapsed and trailing empty
    pages dropped, so downstream chunking sees clean input.
    """
    try:
        reader = PdfReader(BytesIO(data))
    except Exception as exc:
        raise PDFParseError(f"could not read PDF: {exc}") from exc

    pages: list[tuple[str, int]] = []
    for number, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        text = " ".join(text.split())
        if text.strip():
            pages.append((text, number))

    if not pages:
        raise PDFParseError("PDF contains no extractable text")
    return pages
