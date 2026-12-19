"""Parse authorized, unencrypted chapter files with bounded input sizes."""
import io
import re
import tempfile
import zipfile
from pathlib import Path
from fastapi import HTTPException, UploadFile
from pydantic import ValidationError
from ..schemas import ChapterCreate

async def read_chapter(file: UploadFile, number: int) -> ChapterCreate:
    suffix = Path(file.filename or '').suffix.lower()
    if suffix not in ('.txt', '.pdf', '.epub'): raise HTTPException(400, 'Use TXT, PDF, or EPUB')
    content = await file.read(10_000_001)
    if len(content) > 10_000_000: raise HTTPException(413, 'File exceeds 10 MB')
    try:
        if suffix == '.txt':
            text = content.decode('utf-8-sig')
        elif suffix == '.pdf':
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(content))
            if reader.is_encrypted: raise ValueError('Encrypted PDF is not supported')
            if len(reader.pages) > 1000: raise ValueError('PDF exceeds the 1000-page limit')
            text = '\n\n'.join(page.extract_text() or '' for page in reader.pages)
        else:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                entries = archive.infolist()
                if len(entries) > 5000 or sum(item.file_size for item in entries) > 100_000_000:
                    raise ValueError('EPUB expands beyond the import limit')
                if any(item.flag_bits & 1 for item in entries) or 'META-INF/encryption.xml' in archive.namelist():
                    raise ValueError('Encrypted EPUB is not supported')
            from ebooklib import epub, ITEM_DOCUMENT
            from bs4 import BeautifulSoup, NavigableString, Tag
            # Close the writer before EbookLib opens it; Windows does not allow
            # reopening a NamedTemporaryFile with its default sharing mode.
            with tempfile.TemporaryDirectory(prefix='novelstudio-import-') as temp_dir:
                path = Path(temp_dir) / 'book.epub'
                path.write_bytes(content)
                book = epub.read_epub(str(path))
                chapters = []
                for item_id, linear in book.spine:
                    if linear == 'no': continue
                    item = book.get_item_with_id(item_id)
                    if not item or item.get_type() != ITEM_DOCUMENT: continue
                    soup = BeautifulSoup(item.get_content(), 'html.parser')
                    body = soup.body or soup
                    for unwanted in body.find_all(['script', 'style', 'nav']): unwanted.decompose()
                    parts = []
                    def collect(node):
                        if isinstance(node, NavigableString): parts.append(str(node))
                        elif isinstance(node, Tag):
                            for child in node.children: collect(child)
                            if node.name in ('p', 'div', 'section', 'article', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'li', 'blockquote', 'br'):
                                parts.append('\n\n')
                    collect(body)
                    paragraph_text = [' '.join(line.split()) for line in re.split(r'\n\s*\n', ''.join(parts))]
                    chapters.append('\n\n'.join(line for line in paragraph_text if line))
                text = '\n\n'.join(chapter for chapter in chapters if chapter)
        return ChapterCreate(title=Path(file.filename or '').stem, number=number, text=text)
    except (ValidationError, ValueError, UnicodeError, OSError, zipfile.BadZipFile) as exc:
        raise HTTPException(400, f'Unable to read {file.filename}: {exc}') from exc
    except Exception as exc:
        raise HTTPException(400, f'Unable to parse {file.filename}; verify the file is valid and unencrypted') from exc
