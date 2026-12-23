"""Parse authorized, unencrypted chapter files with bounded input sizes."""
import io
import json
import os
import posixpath
import re
import subprocess
import sys
import tempfile
from threading import BoundedSemaphore
from itertools import islice
import zipfile
from pathlib import Path
from fastapi import HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool
from pydantic import ValidationError
from ..schemas import ChapterCreate

MAX_CHAPTER_CHARS = 200_000
# Bound intermediate HTML text too; very large whitespace-only XHTML should
# not allocate unbounded memory before the final chapter limit is checked.
MAX_RAW_EPUB_TEXT_CHARS = 400_000
MAX_EPUB_READ_BYTES = 100_000_000
MAX_EPUB_READS = 10_000
IMPORT_TIMEOUT_SECONDS = 30
IMPORT_SLOTS = BoundedSemaphore(2)


def read_bounded_epub(path):
    """Bound repeated manifest reads as well as the size of the ZIP itself."""
    from ebooklib import epub

    class BoundedReader(epub.EpubReader):
        read_bytes = 0
        read_count = 0

        def read_file(self, name):
            info = self.zf.getinfo(posixpath.normpath(name))
            self.read_count += 1
            self.read_bytes += info.file_size
            if self.read_count > MAX_EPUB_READS or self.read_bytes > MAX_EPUB_READ_BYTES:
                raise ValueError('EPUB exceeds the archive read limit')
            return super().read_file(name)

    reader = BoundedReader(str(path))
    try:
        book = reader.load()
        reader.process()
        return book
    finally:
        if reader.zf is not None:
            reader.zf.close()


def append_chapter_text(parts, text, size):
    if not text: return size
    size += len(text) + (2 if parts else 0)
    if size > MAX_CHAPTER_CHARS:
        raise ValueError('Extracted chapter exceeds the 200,000-character limit')
    parts.append(text)
    return size


async def read_chapter(file: UploadFile, number: int) -> ChapterCreate:
    suffix = Path(file.filename or '').suffix.lower()
    if suffix not in ('.txt', '.pdf', '.epub'): raise HTTPException(400, 'Use TXT, PDF, or EPUB')
    content = await file.read(10_000_001)
    if len(content) > 10_000_000: raise HTTPException(413, 'File exceeds 10 MB')
    # Keep the event loop available; complex documents also run in a disposable
    # process so parser timeouts do not leave a stuck thread in the API.
    parser = parse_chapter if suffix == '.txt' else parse_isolated
    return await run_in_threadpool(parser, file.filename, number, suffix, content)


def isolated_import_request(suffix: str, content: bytes) -> dict:
    # Credentials are not needed by document parsers. Keep the normal runtime
    # environment for platform compatibility but drop common secret variables.
    env = {key: value for key, value in os.environ.items()
           if not any(token in key.upper() for token in ('API_KEY', 'TOKEN', 'SECRET', 'PASSWORD', 'CREDENTIAL'))}
    if not IMPORT_SLOTS.acquire(timeout=IMPORT_TIMEOUT_SECONDS):
        raise HTTPException(503, 'Document import is busy; try again')
    try:
        result = subprocess.run([sys.executable, '-m', 'backend.services.import_worker', suffix],
                                input=content, capture_output=True, timeout=IMPORT_TIMEOUT_SECONDS, env=env,
                                cwd=Path(__file__).resolve().parents[2], check=False)
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(408, 'Document import exceeded the time limit') from exc
    except OSError as exc:
        raise HTTPException(503, 'Document parser could not be started') from exc
    finally:
        IMPORT_SLOTS.release()
    if result.returncode != 0:
        raise HTTPException(400, 'Document parser failed; verify the file is valid and unencrypted')
    try:
        response = json.loads(result.stdout)
        if not isinstance(response, dict): raise ValueError('Invalid parser response')
        if response.get('error'):
            raise HTTPException(400, str(response['error'])[:500])
        return response
    except HTTPException:
        raise
    except (ValueError, KeyError, TypeError, ValidationError) as exc:
        raise HTTPException(400, 'Document parser returned an invalid response') from exc


def parse_isolated(filename: str | None, number: int, suffix: str, content: bytes) -> ChapterCreate:
    response=isolated_import_request(suffix,content)
    try: return ChapterCreate(title=Path(filename or '').stem, number=number, text=response['text'])
    except (KeyError, TypeError, ValidationError) as exc:
        raise HTTPException(400, 'Document parser returned an invalid response') from exc


def parse_epub_preview(content: bytes) -> list[dict[str,str]]:
    response=isolated_import_request('epub_sections',content)
    sections=response.get('sections')
    if not isinstance(sections,list) or not 1<=len(sections)<=500:
        raise HTTPException(400,'EPUB preview returned invalid sections')
    result=[];total=0
    for section in sections:
        if not isinstance(section,dict) or set(section)!={'title','text'}:
            raise HTTPException(400,'EPUB preview returned invalid sections')
        try: chapter=ChapterCreate(title=section['title'],number=1,text=section['text'])
        except (TypeError,ValidationError) as exc: raise HTTPException(400,'EPUB preview returned invalid sections') from exc
        total+=len(chapter.text)
        if total>4_000_000:raise HTTPException(400,'EPUB preview exceeds the text limit')
        result.append({'title':chapter.title,'text':chapter.text})
    return result


def parse_pdf_preview(content: bytes) -> dict:
    response = isolated_import_request('pdf_sections', content)
    sections = response.get('sections')
    if not isinstance(sections, list) or not 1 <= len(sections) <= 500:
        raise HTTPException(400, 'PDF preview returned invalid pages')
    result, total = [], 0
    for section in sections:
        if not isinstance(section, dict) or set(section) != {'title', 'text'}:
            raise HTTPException(400, 'PDF preview returned invalid pages')
        try:
            chapter = ChapterCreate(title=section['title'], number=1, text=section['text'])
        except (TypeError, ValidationError) as exc:
            raise HTTPException(400, 'PDF preview returned invalid pages') from exc
        total += len(chapter.text)
        if total > 4_000_000:
            raise HTTPException(400, 'PDF preview exceeds the text limit')
        result.append({'title': chapter.title, 'text': chapter.text})
    skipped = response.get('skipped_pages')
    if (not isinstance(skipped, list) or len(skipped) > 1000 or
        any(type(number) is not int or number < 1 or number > 1000 for number in skipped) or
        skipped != sorted(set(skipped))):
        raise HTTPException(400, 'PDF preview returned invalid page information')
    return {'sections': result, 'skipped_pages': skipped}


async def read_pdf_preview(file: UploadFile) -> dict:
    if Path(file.filename or '').suffix.lower() != '.pdf':
        raise HTTPException(400, 'Choose a PDF file')
    content = await file.read(10_000_001)
    if len(content) > 10_000_000:
        raise HTTPException(413, 'File exceeds 10 MB')
    return await run_in_threadpool(parse_pdf_preview, content)


async def read_epub_preview(file: UploadFile) -> list[dict[str,str]]:
    if Path(file.filename or '').suffix.lower()!='.epub':raise HTTPException(400,'Choose an EPUB file')
    content=await file.read(10_000_001)
    if len(content)>10_000_000:raise HTTPException(413,'File exceeds 10 MB')
    return await run_in_threadpool(parse_epub_preview,content)


def parse_chapter(filename: str | None, number: int, suffix: str, content: bytes) -> ChapterCreate:
    try:
        if suffix == '.txt':
            text = content.decode('utf-8-sig')
        elif suffix == '.pdf':
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(content))
            if reader.is_encrypted: raise ValueError('Encrypted PDF is not supported')
            if len(reader.pages) > 1000: raise ValueError('PDF exceeds the 1000-page limit')
            pages, size = [], 0
            for page in reader.pages:
                size = append_chapter_text(pages, page.extract_text() or '', size)
            text = '\n\n'.join(pages)
        else:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                entries = archive.infolist()
                if len(entries) > 5000 or sum(item.file_size for item in entries) > 100_000_000:
                    raise ValueError('EPUB expands beyond the import limit')
                if any(item.flag_bits & 1 for item in entries) or 'META-INF/encryption.xml' in archive.namelist():
                    raise ValueError('Encrypted EPUB is not supported')
            from ebooklib import ITEM_DOCUMENT
            from bs4 import BeautifulSoup, NavigableString, Tag
            # Close the writer before EbookLib opens it; Windows does not allow
            # reopening a NamedTemporaryFile with its default sharing mode.
            with tempfile.TemporaryDirectory(prefix='novelstudio-import-') as temp_dir:
                path = Path(temp_dir) / 'book.epub'
                path.write_bytes(content)
                book = read_bounded_epub(path)
                chapters, size = [], 0
                for item_id, linear in book.spine:
                    if linear == 'no': continue
                    item = book.get_item_with_id(item_id)
                    if not item or item.get_type() != ITEM_DOCUMENT: continue
                    soup = BeautifulSoup(item.get_content(), 'html.parser')
                    body = soup.body or soup
                    for unwanted in body.find_all(['script', 'style', 'nav']): unwanted.decompose()
                    parts, raw_size = [], 0
                    block_tags = ('p', 'div', 'section', 'article', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'li', 'blockquote', 'br')
                    # Iterative traversal avoids recursion overflow on deeply nested XHTML.
                    stack = [(body, False)]
                    while stack:
                        node, closing = stack.pop()
                        if closing:
                            parts.append('\n\n'); raw_size += 2
                        elif isinstance(node, NavigableString):
                            fragment = str(node); raw_size += len(fragment); parts.append(fragment)
                        elif isinstance(node, Tag):
                            if node.name in block_tags: stack.append((node, True))
                            stack.extend((child, False) for child in reversed(node.contents))
                        if raw_size > MAX_RAW_EPUB_TEXT_CHARS:
                            raise ValueError('EPUB text exceeds the import limit')
                    paragraph_text = [' '.join(line.split()) for line in re.split(r'\n\s*\n', ''.join(parts))]
                    size = append_chapter_text(chapters, '\n\n'.join(line for line in paragraph_text if line), size)
                text = '\n\n'.join(chapters)
        return ChapterCreate(title=Path(filename or '').stem, number=number, text=text)
    except (ValidationError, ValueError, UnicodeError, OSError, zipfile.BadZipFile) as exc:
        raise HTTPException(400, f'Unable to read {filename}: {exc}') from exc
    except Exception as exc:
        raise HTTPException(400, f'Unable to parse {filename}; verify the file is valid and unencrypted') from exc


def parse_text_preview(content: bytes) -> list[dict[str, str]]:
    """Suggest chapter boundaries in UTF-8 text without discarding source text."""
    try:
        text = content.decode('utf-8-sig')
    except UnicodeDecodeError as exc:
        raise HTTPException(400, 'TXT files must be UTF-8 encoded') from exc
    if len(text) > 4_000_000:
        raise HTTPException(400, 'TXT preview exceeds the 4,000,000-character limit')
    if not text.strip():
        raise HTTPException(400, 'TXT file is empty')
    # Restrict matching to short standalone English chapter headings. These are
    # suggestions only; the reviewer can split, merge and reorder them.
    heading = re.compile(r'(?im)^[ \t]*(?:chapter|prologue|epilogue)\b[^\r\n]{0,180}(?=\r?$)')
    matches = list(islice(heading.finditer(text), 501))
    if len(matches) > 500:
        raise HTTPException(400, 'TXT preview exceeds the 500-section limit')
    boundaries = [match.start() for match in matches]
    if not boundaries:
        boundaries = [0]
    elif boundaries[0] and text[:boundaries[0]].strip():
        boundaries.insert(0, 0)
    else:
        # Preserve leading whitespace with the first detected chapter.
        boundaries[0] = 0
    boundaries.append(len(text))
    sections = []
    for start, end in zip(boundaries, boundaries[1:]):
        part = text[start:end]
        title_match = heading.search(part)
        if title_match and part[:title_match.start()].strip():
            title_match = None
        title = title_match.group().strip() if title_match else ('Opening text' if matches else 'Imported text')
        if len(part) > MAX_CHAPTER_CHARS:
            raise HTTPException(400, 'A TXT candidate exceeds the 200,000-character chapter limit; split the file before import')
        sections.append({'title': title[:200], 'text': part})
    if len(sections) > 500:
        raise HTTPException(400, 'TXT preview exceeds the 500-section limit')
    return sections


async def read_text_preview(file: UploadFile) -> list[dict[str, str]]:
    if Path(file.filename or '').suffix.lower() != '.txt':
        raise HTTPException(400, 'Choose a TXT file')
    content = await file.read(10_000_001)
    if len(content) > 10_000_000:
        raise HTTPException(413, 'File exceeds 10 MB')
    return await run_in_threadpool(parse_text_preview, content)
