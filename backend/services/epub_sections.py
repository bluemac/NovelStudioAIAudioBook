"""Extract reviewable EPUB spine sections; section boundaries are not guaranteed chapters."""
import io
import re
import tempfile
import zipfile
from pathlib import Path

from ebooklib import ITEM_DOCUMENT
from bs4 import BeautifulSoup, NavigableString, Tag
from .imports import MAX_CHAPTER_CHARS, MAX_RAW_EPUB_TEXT_CHARS, read_bounded_epub

MAX_EPUB_SECTIONS = 500
MAX_EPUB_PREVIEW_CHARS = 4_000_000


def extract_sections(content: bytes) -> list[dict[str, str]]:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        entries=archive.infolist()
        if len(entries)>5000 or sum(entry.file_size for entry in entries)>100_000_000:
            raise ValueError('EPUB expands beyond the import limit')
        if any(entry.flag_bits & 1 for entry in entries) or 'META-INF/encryption.xml' in archive.namelist():
            raise ValueError('Encrypted EPUB is not supported')
    with tempfile.TemporaryDirectory(prefix='novelstudio-epub-preview-') as temp:
        path=Path(temp)/'book.epub';path.write_bytes(content);book=read_bounded_epub(path)
        sections=[];total=0
        for item_id,linear in book.spine:
            if linear=='no':continue
            item=book.get_item_with_id(item_id)
            if not item or item.get_type()!=ITEM_DOCUMENT:continue
            soup=BeautifulSoup(item.get_content(),'html.parser');body=soup.body or soup
            for node in body.find_all(['script','style','nav']):node.decompose()
            heading=body.find(['h1','h2','h3'])
            title=' '.join(heading.stripped_strings)[:200] if heading else ''
            parts=[];size=0;blocks=('p','div','section','article','h1','h2','h3','h4','h5','h6','li','blockquote','br')
            stack=[(body,False)]
            while stack:
                node,closing=stack.pop()
                if closing:parts.append('\n\n');size+=2
                elif isinstance(node,NavigableString):
                    fragment=str(node);parts.append(fragment);size+=len(fragment)
                elif isinstance(node,Tag):
                    if node.name in blocks:stack.append((node,True))
                    stack.extend((child,False) for child in reversed(node.contents))
                if size>MAX_RAW_EPUB_TEXT_CHARS:raise ValueError('EPUB section text exceeds the import limit')
            text='\n\n'.join(line for line in (' '.join(line.split()) for line in re.split(r'\n\s*\n',''.join(parts))) if line)
            if not text:continue
            if len(text)>MAX_CHAPTER_CHARS:raise ValueError('EPUB section exceeds the 200,000-character chapter limit')
            total+=len(text)
            if total>MAX_EPUB_PREVIEW_CHARS:raise ValueError('EPUB preview exceeds the 4,000,000-character limit')
            if len(sections)>=MAX_EPUB_SECTIONS:raise ValueError('EPUB contains more than 500 reviewable sections')
            sections.append({'title':title or f'Section {len(sections)+1}','text':text})
        if not sections:raise ValueError('EPUB has no readable sections')
        return sections
