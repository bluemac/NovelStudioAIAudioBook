"""Extract bounded PDF pages for review; pages are not chapter boundaries."""
import io
import re
from pypdf import PdfReader


def extract_preview(content: bytes) -> dict:
    reader = PdfReader(io.BytesIO(content))
    if reader.is_encrypted:
        raise ValueError('Encrypted PDF is not supported')
    if len(reader.pages) > 1000:
        raise ValueError('PDF exceeds the 1000-page limit')
    sections, skipped, total = [], [], 0
    for number, page in enumerate(reader.pages, 1):
        text = page.extract_text() or ''
        if not text.strip():
            skipped.append(number)
            continue
        if len(text) > 200_000:
            raise ValueError('A PDF page exceeds the 200,000-character chapter limit')
        total += len(text)
        if total > 4_000_000:
            raise ValueError('PDF preview exceeds the 4,000,000-character limit')
        if len(sections) >= 500:
            raise ValueError('PDF has more than 500 reviewable pages')
        sections.append({'title': f'Page {number}', 'text': text, 'page_number': number})
    if not sections:
        raise ValueError('PDF has no extractable text; scanned documents are not supported')
    # Group following pages only after an explicit, short first-line heading.
    # Unheaded opening pages remain separate; boundaries still require review.
    grouped = []
    in_chapter = False
    previous_page = None
    for page in sections:
        if previous_page is not None and page['page_number'] != previous_page + 1:
            in_chapter = False
        previous_page = page['page_number']
        first = next((line.strip() for line in page['text'].splitlines() if line.strip()), '')
        heading = re.fullmatch(r'(?:chapter|prologue|epilogue)\b[^\r\n]{0,180}', first, re.IGNORECASE)
        if heading:
            grouped.append({'title': first[:200], 'text': page['text']})
            in_chapter = True
        elif in_chapter and len(grouped[-1]['text']) + 2 + len(page['text']) <= 200_000:
            grouped[-1]['text'] += '\n\n' + page['text']
        else:
            grouped.append({'title': page['title'], 'text': page['text']})
            # A long chapter continues in a separate, reviewable candidate.
            if in_chapter:
                grouped[-1]['title'] += ' (continued)'
    if sum(len(section['text']) for section in grouped) > 4_000_000:
        raise ValueError('PDF preview exceeds the 4,000,000-character limit')
    return {'sections': grouped, 'skipped_pages': skipped}


def extract_sections(content: bytes) -> list[dict[str, str]]:
    return extract_preview(content)['sections']
