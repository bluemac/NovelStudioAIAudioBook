"""Extract bounded PDF pages for review; pages are not chapter boundaries."""
import io
from pypdf import PdfReader


def extract_sections(content: bytes) -> list[dict[str, str]]:
    reader = PdfReader(io.BytesIO(content))
    if reader.is_encrypted:
        raise ValueError('Encrypted PDF is not supported')
    if len(reader.pages) > 1000:
        raise ValueError('PDF exceeds the 1000-page limit')
    sections, total = [], 0
    for number, page in enumerate(reader.pages, 1):
        text = page.extract_text() or ''
        if not text.strip():
            continue
        if len(text) > 200_000:
            raise ValueError('A PDF page exceeds the 200,000-character chapter limit')
        total += len(text)
        if total > 4_000_000:
            raise ValueError('PDF preview exceeds the 4,000,000-character limit')
        if len(sections) >= 500:
            raise ValueError('PDF has more than 500 reviewable pages')
        sections.append({'title': f'Page {number}', 'text': text})
    if not sections:
        raise ValueError('PDF has no extractable text; scanned documents are not supported')
    return sections
