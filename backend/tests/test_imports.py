from ebooklib import epub
import pytest


def test_import_parsing_does_not_block_event_loop(monkeypatch):
    import asyncio
    import io
    import threading
    from starlette.datastructures import UploadFile
    from backend.services import imports

    started, release = threading.Event(), threading.Event()
    def slow_parse(filename, number, suffix, content):
        started.set()
        if not release.wait(2): raise RuntimeError('test timed out')
        return (filename, number, suffix, content)
    monkeypatch.setattr(imports, 'parse_chapter', slow_parse)

    async def exercise():
        task = asyncio.create_task(imports.read_chapter(UploadFile(filename='book.txt', file=io.BytesIO(b'text')), 1))
        try:
            assert await asyncio.to_thread(started.wait, 1)
            # This event-loop task runs while synchronous parsing remains blocked.
            assert not task.done()
        finally:
            release.set()
        assert await task == ('book.txt', 1, '.txt', b'text')
    asyncio.run(exercise())


def test_epub_uses_reading_order_and_paragraphs(client, tmp_path):
    book = epub.EpubBook()
    book.set_identifier('test-epub')
    book.set_title('Import test')
    book.set_language('en')
    first = epub.EpubHtml(title='First', file_name='first.xhtml', uid='first')
    first.content = '<html><body><p>First <em>chapter</em> starts.</p><p>Another paragraph.</p></body></html>'
    second = epub.EpubHtml(title='Second', file_name='second.xhtml', uid='second')
    second.content = '<html><body><p>The second chapter.</p></body></html>'
    extra = epub.EpubHtml(title='Extra', file_name='extra.xhtml', uid='extra')
    extra.content = '<html><body><p>Unreferenced content.</p></body></html>'
    # Manifest order differs from the specified reading order.
    for item in (second, extra, first): book.add_item(item)
    book.add_item(epub.EpubNcx())
    book.spine = ['first', 'second']
    path = tmp_path / 'book.epub'
    epub.write_epub(str(path), book)
    novel = client.post('/api/novels', json={'title':'EPUB import'}).json()
    response = client.post(f"/api/novels/{novel['id']}/import", files={'file':('book.epub', path.read_bytes(), 'application/epub+zip')})
    assert response.status_code == 201, response.text
    assert response.json()['text'] == 'First chapter starts.\n\nAnother paragraph.\n\nThe second chapter.'


def test_pdf_extraction_stops_at_chapter_limit(monkeypatch):
    import pypdf
    from fastapi import HTTPException
    from backend.services.imports import parse_chapter
    seen = []
    class Page:
        def extract_text(self):
            seen.append(1)
            return 'A' * 100_001
    class Reader:
        is_encrypted = False
        pages = [Page(), Page(), Page()]
        def __init__(self, stream): pass
    monkeypatch.setattr(pypdf, 'PdfReader', Reader)
    with pytest.raises(HTTPException, match='200,000-character limit'):
        parse_chapter('book.pdf', 1, '.pdf', b'fake')
    assert len(seen) == 2


def test_epub_rejects_oversized_extracted_text(client, tmp_path):
    book = epub.EpubBook(); book.set_identifier('large'); book.set_title('Large'); book.set_language('en')
    item = epub.EpubHtml(title='One', file_name='one.xhtml', uid='one')
    item.content = '<html><body><p>' + ('A' * 210_000) + '</p></body></html>'
    book.add_item(item); book.add_item(epub.EpubNcx()); book.spine = ['one']
    path = tmp_path / 'large.epub'; epub.write_epub(str(path), book)
    novel = client.post('/api/novels', json={'title': 'Bounded EPUB'}).json()
    result = client.post(f"/api/novels/{novel['id']}/import", files={'file': ('large.epub', path.read_bytes(), 'application/epub+zip')})
    assert result.status_code == 400
    assert '200,000-character limit' in result.text


@pytest.mark.parametrize('limit_name,limit', [('MAX_EPUB_READS', 6), ('MAX_EPUB_READ_BYTES', 4000)])
def test_epub_repeated_manifest_reads_are_bounded(tmp_path, monkeypatch, limit_name, limit):
    import io
    import zipfile
    from fastapi import HTTPException
    from backend.services import imports

    book = epub.EpubBook(); book.set_identifier('repeated'); book.set_title('Repeated'); book.set_language('en')
    item = epub.EpubHtml(title='One', file_name='one.xhtml', uid='one')
    item.content = '<html><body><p>' + ('A' * 1000) + '</p></body></html>'
    book.add_item(item); book.spine = ['one']
    path = tmp_path / 'repeated.epub'; epub.write_epub(str(path), book)
    content = io.BytesIO()
    with zipfile.ZipFile(path) as source, zipfile.ZipFile(content, 'w') as target:
        for entry in source.infolist():
            data = source.read(entry)
            if entry.filename.endswith('.opf'):
                extra = b''.join(
                    f'<item id="copy{i}" href="one.xhtml" media-type="application/xhtml+xml"/>'.encode()
                    for i in range(10)
                )
                data = data.replace(b'</manifest>', extra + b'</manifest>')
            target.writestr(entry, data)
    monkeypatch.setattr(imports, limit_name, limit)
    with pytest.raises(HTTPException, match='archive read limit'):
        imports.parse_chapter('book.epub', 1, '.epub', content.getvalue())


def test_isolated_parser_timeout_failure_and_credential_exclusion(monkeypatch):
    import json
    import subprocess
    from fastapi import HTTPException
    from backend.services import imports

    monkeypatch.setenv('TEST_API_KEY', 'never-pass-this-secret')
    calls=[]
    def success(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps({'text':'A star fell.'}).encode())
    monkeypatch.setattr(imports.subprocess, 'run', success)
    chapter=imports.parse_isolated('My Chapter.pdf', 3, '.pdf', b'document')
    assert (chapter.title,chapter.number,chapter.text)==('My Chapter',3,'A star fell.')
    command,kwargs=calls[0]
    assert command[-1]=='.pdf' and kwargs['timeout']==imports.IMPORT_TIMEOUT_SECONDS
    assert 'TEST_API_KEY' not in kwargs['env'] and kwargs['input']==b'document'
    def timeout(command, **kwargs): raise subprocess.TimeoutExpired(command, 30)
    monkeypatch.setattr(imports.subprocess, 'run', timeout)
    with pytest.raises(HTTPException) as error: imports.parse_isolated('book.pdf',1,'.pdf',b'fake')
    assert error.value.status_code==408
    monkeypatch.setattr(imports.subprocess, 'run', lambda command, **kwargs: subprocess.CompletedProcess(command, -9, stdout=b''))
    with pytest.raises(HTTPException) as error: imports.parse_isolated('book.pdf',1,'.pdf',b'fake')
    assert error.value.status_code==400


def test_pdf_import_in_child_process(client):
    import io
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer=PdfWriter()
    page=writer.add_blank_page(width=300, height=300)
    font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
    page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):writer._add_object(font)})})
    content=DecodedStreamObject();content.set_data(b'BT /F1 12 Tf 20 200 Td (A star fell.) Tj ET')
    page[NameObject('/Contents')]=writer._add_object(content)
    output=io.BytesIO();writer.write(output)
    novel=client.post('/api/novels',json={'title':'PDF import'}).json()
    response=client.post(f"/api/novels/{novel['id']}/import",files={'file':('Opening.pdf',output.getvalue(),'application/pdf')})
    assert response.status_code==201, response.text
    assert response.json()['title']=='Opening'
    assert 'A star fell.' in response.json()['text']


def test_isolated_parser_rejects_work_when_all_slots_are_busy(monkeypatch):
    from fastapi import HTTPException
    from backend.services import imports
    class Busy:
        def acquire(self, timeout): return False
        def release(self): pytest.fail('Unacquired slot was released')
    monkeypatch.setattr(imports, 'IMPORT_SLOTS', Busy())
    monkeypatch.setattr(imports.subprocess, 'run', lambda *args, **kwargs: pytest.fail('Busy parser started'))
    with pytest.raises(HTTPException) as error: imports.parse_isolated('book.pdf',1,'.pdf',b'fake')
    assert error.value.status_code==503


def test_import_resource_limits_are_requested_on_linux(monkeypatch):
    resource = pytest.importorskip('resource')
    from backend.services import import_worker
    calls=[]
    monkeypatch.setattr(import_worker.sys, 'platform', 'linux')
    monkeypatch.setattr(resource, 'setrlimit', lambda limit, values: calls.append((limit, values)))
    import_worker.apply_resource_limits()
    assert (resource.RLIMIT_CPU, (20,21)) in calls
    assert (resource.RLIMIT_AS, (1_500_000_000,1_500_000_000)) in calls


def test_episode_number_limits_reject_overflow_and_leave_batch_unchanged(client, monkeypatch):
    from backend.api import main
    novel=client.post('/api/novels',json={'title':'Episode number limit'}).json()
    base=f"/api/novels/{novel['id']}"
    direct=client.post(base+'/chapters',json={'number':2147483648,'title':'Too large','text':'A star fell.'})
    assert direct.status_code==422
    single=client.post(base+'/import?number=2147483648',files={'file':('one.txt',b'A star fell.','text/plain')})
    assert single.status_code==422
    monkeypatch.setattr(main,'read_chapter',lambda *args: pytest.fail('Out-of-range batch must not parse files'))
    batch=client.post(base+'/import-many?number=2147483647',files=[('files',('one.txt',b'One','text/plain')),('files',('two.txt',b'Two','text/plain'))])
    assert batch.status_code==400
    assert client.get(base+'/chapters').json()==[]
    assert client.get(base+'/story-entities',params={'chapter':2147483648}).status_code==422
    assert client.get('/api/continuity-proposals/1/entity-suggestions',params={'subject':'Lantern','chapter':2147483648}).status_code==422


def test_chapter_scoped_records_reject_unrepresentable_future_bounds():
    from pydantic import ValidationError
    from backend.schemas import CharacterAliasWrite, ReferenceItemWrite, StoryEntityCreate, StoryFactWrite
    invalid=2147483648
    for schema, payload in [
        (CharacterAliasWrite, {'name':'Alias','known_from':invalid}),
        (ReferenceItemWrite, {'image_asset_id':1,'start_chapter':invalid}),
        (StoryEntityCreate, {'category':'object','name':'Lantern','known_from':invalid}),
        (StoryFactWrite, {'category':'object','subject':'Lantern','content':'Blue','start_chapter':1,'end_chapter':invalid}),
    ]:
        with pytest.raises(ValidationError): schema.model_validate(payload)


def test_epub_section_preview_and_atomic_reviewed_batch(client,tmp_path):
    from uuid import uuid4
    book=epub.EpubBook();book.set_identifier('split');book.set_title('Preview');book.set_language('en')
    first=epub.EpubHtml(title='First',file_name='first.xhtml',uid='first')
    first.content='<html><body><h1>The First Gate</h1><p>Mira walks.</p><script>ignore me</script></body></html>'
    second=epub.EpubHtml(title='Second',file_name='second.xhtml',uid='second')
    second.content='<html><body><h1>The Second Gate</h1><p>Rowan waits.</p></body></html>'
    hidden=epub.EpubHtml(title='Nonlinear',file_name='hidden.xhtml',uid='hidden');hidden.content='<html><body><p>Skip me.</p></body></html>'
    for item in (second,hidden,first):book.add_item(item)
    book.add_item(epub.EpubNcx());book.spine=['first',('hidden','no'),'second']
    path=tmp_path/'preview.epub';epub.write_epub(str(path),book)
    novel=client.post('/api/novels',json={'title':'Preview import'}).json();base=f"/api/novels/{novel['id']}"
    preview=client.post(base+'/epub-preview',files={'file':('book.epub',path.read_bytes(),'application/epub+zip')})
    assert preview.status_code==200,preview.text
    sections=preview.json()['sections'];assert [s['title'] for s in sections]==['The First Gate','The Second Gate']
    assert sections[0]['text']=='The First Gate\n\nMira walks.' and 'ignore me' not in sections[0]['text']
    assert client.get(base+'/chapters').json()==[]
    chapters=[{**section,'number':i+1} for i,section in enumerate(sections)]
    token=str(uuid4());headers={'Idempotency-Key':token}
    created=client.post(base+'/chapters/batch',json={'chapters':chapters},headers=headers)
    assert created.status_code==201,created.text
    assert [item['number'] for item in created.json()]==[1,2]
    assert client.post(base+'/chapters/batch',json={'chapters':chapters},headers=headers).json()==created.json()
    assert client.post(base+'/chapters/batch',json={'chapters':[chapters[0]]},headers=headers).status_code==409
    conflict=client.post(base+'/chapters/batch',json={'chapters':[{'number':3,'title':'New','text':'new'},chapters[0]]})
    assert conflict.status_code==409
    assert [item['number'] for item in client.get(base+'/chapters').json()]==[1,2]


def test_epub_preview_rejects_wrong_type_and_unreadable_archive(client):
    novel=client.post('/api/novels',json={'title':'Invalid preview'}).json();url=f"/api/novels/{novel['id']}/epub-preview"
    assert client.post(url,files={'file':('book.txt',b'text','text/plain')}).status_code==400
    assert client.post(url,files={'file':('book.epub',b'not an epub','application/epub+zip')}).status_code==400
    assert client.get(f"/api/novels/{novel['id']}/chapters").json()==[]


def test_epub_preview_limits_spine_sections_and_encryption(monkeypatch):
    import io
    import zipfile
    from ebooklib import ITEM_DOCUMENT
    from backend.services import epub_sections
    class Item:
        def get_type(self): return ITEM_DOCUMENT
        def get_content(self): return b'<html><body><p>Readable text.</p></body></html>'
    class Book:
        spine=[(str(i),'yes') for i in range(501)]
        def get_item_with_id(self,_item):return Item()
    monkeypatch.setattr(epub_sections,'read_bounded_epub',lambda _path:Book())
    content=io.BytesIO()
    with zipfile.ZipFile(content,'w') as archive:archive.writestr('a.txt','safe')
    with pytest.raises(ValueError,match='more than 500'):
        epub_sections.extract_sections(content.getvalue())
    encrypted=io.BytesIO()
    with zipfile.ZipFile(encrypted,'w') as archive:archive.writestr('META-INF/encryption.xml','locked')
    with pytest.raises(ValueError,match='Encrypted EPUB'):
        epub_sections.extract_sections(encrypted.getvalue())


def test_epub_preview_parser_excludes_credentials_and_validates_response(monkeypatch):
    import json
    import subprocess
    from fastapi import HTTPException
    from backend.services import imports
    monkeypatch.setenv('TEST_API_KEY','secret-for-test-only')
    seen=[]
    def run(command,**kwargs):
        seen.append((command,kwargs))
        return subprocess.CompletedProcess(command,0,stdout=json.dumps({'sections':[{'title':'One','text':'Text'}]}).encode())
    monkeypatch.setattr(imports.subprocess,'run',run)
    assert imports.parse_epub_preview(b'epub')==[{'title':'One','text':'Text'}]
    assert seen[0][0][-1]=='epub_sections' and 'TEST_API_KEY' not in seen[0][1]['env']
    def malformed(command,**kwargs):return subprocess.CompletedProcess(command,0,stdout=b'{"sections":[{"title":"One","text":" "}]}')
    monkeypatch.setattr(imports.subprocess,'run',malformed)
    with pytest.raises(HTTPException,match='invalid sections'):
        imports.parse_epub_preview(b'epub')


def test_text_preview_preserves_source_and_does_not_create_chapters(client):
    novel = client.post('/api/novels', json={'title': 'Text preview'}).json()
    base = f"/api/novels/{novel['id']}"
    source = '\n\nChapter 1: Arrival\r\nA lantern shone.\r\n\r\nChapter 2\r\nThe gate opened.'
    response = client.post(base + '/text-preview', files={'file': ('book.txt', source.encode(), 'text/plain')})
    assert response.status_code == 200, response.text
    sections = response.json()['sections']
    assert len(sections) == 2
    assert ''.join(section['text'] for section in sections) == source
    assert client.get(base + '/chapters').json() == []
    batch = [{'title': section['title'], 'number': i + 1, 'text': section['text']} for i, section in enumerate(sections)]
    saved = client.post(base + '/chapters/batch', json={'chapters': batch})
    assert saved.status_code == 201
    assert ''.join(section['text'] for section in saved.json()) == source


def test_text_preview_rejects_invalid_and_oversized_inputs(client):
    novel = client.post('/api/novels', json={'title': 'Text limits'}).json()
    path = f"/api/novels/{novel['id']}/text-preview"
    def send(name, content):
        return client.post(path, files={'file': (name, content, 'text/plain')})
    assert send('book.pdf', b'Chapter 1').status_code == 400
    assert send('book.txt', b'\xff').status_code == 400
    assert send('book.txt', b'  \n').status_code == 400
    assert send('book.txt', b'x' * 200_001).status_code == 400
    no_headings = send('book.txt', b'An ordinary opening.')
    assert no_headings.status_code == 200
    assert no_headings.json()['sections'] == [{'title': 'Imported text', 'text': 'An ordinary opening.'}]


def test_text_preview_limits_candidates_and_total_text():
    from fastapi import HTTPException
    from backend.services.imports import parse_text_preview
    with pytest.raises(HTTPException, match='500-section'):
        parse_text_preview(('Chapter 1\nText\n' * 501).encode())
    with pytest.raises(HTTPException, match='4,000,000-character'):
        parse_text_preview(('x' * 4_000_001).encode())


def test_text_preview_keeps_opening_and_unicode_exactly():
    from backend.services.imports import parse_text_preview
    source = 'Preface — a memory 🕯️\n\nCHAPTER I\nFirst.\n\nChapter II: Return\nSecond.\n'
    sections = parse_text_preview(source.encode('utf-8'))
    assert [item['title'] for item in sections] == ['Opening text', 'CHAPTER I', 'Chapter II: Return']
    assert ''.join(item['text'] for item in sections) == source


def test_pdf_preview_extracts_pages_without_creating_chapters(client):
    import io
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    writer = PdfWriter()
    for index, text in enumerate((b'A star fell.', b'The gate opened.')):
        if index: writer.add_blank_page(width=300, height=300)
        page = writer.add_blank_page(width=300, height=300)
        font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
        stream = DecodedStreamObject(); stream.set_data(b'BT /F1 12 Tf 20 200 Td (' + text + b') Tj ET')
        page[NameObject('/Contents')] = writer._add_object(stream)
    data = io.BytesIO(); writer.write(data)
    novel = client.post('/api/novels', json={'title': 'PDF pages'}).json()
    base = f"/api/novels/{novel['id']}"
    response = client.post(base + '/pdf-preview', files={'file': ('book.pdf', data.getvalue(), 'application/pdf')})
    assert response.status_code == 200, response.text
    pages = response.json()['sections']
    assert [page['title'] for page in pages] == ['Page 1', 'Page 3']
    assert response.json()['skipped_pages'] == [2]
    assert 'A star fell.' in pages[0]['text'] and 'The gate opened.' in pages[1]['text']
    assert client.get(base + '/chapters').json() == []


def test_pdf_preview_rejects_wrong_type_and_empty_scanned_document(client):
    import io
    from pypdf import PdfWriter
    novel = client.post('/api/novels', json={'title': 'Empty PDF'}).json()
    url = f"/api/novels/{novel['id']}/pdf-preview"
    assert client.post(url, files={'file': ('book.txt', b'text', 'text/plain')}).status_code == 400
    writer = PdfWriter(); writer.add_blank_page(width=100, height=100)
    data = io.BytesIO(); writer.write(data)
    response = client.post(url, files={'file': ('book.pdf', data.getvalue(), 'application/pdf')})
    assert response.status_code == 400
    assert 'no extractable text' in response.text


def test_pdf_preview_bounds_and_encryption(monkeypatch):
    from backend.services import pdf_sections
    class Page:
        def extract_text(self): return 'Extracted.'
    class Reader:
        is_encrypted = False
        pages = [Page()] * 501
        def __init__(self, stream): pass
    monkeypatch.setattr(pdf_sections, 'PdfReader', Reader)
    with pytest.raises(ValueError, match='500 reviewable'):
        pdf_sections.extract_sections(b'pdf')
    Reader.is_encrypted = True
    with pytest.raises(ValueError, match='Encrypted'):
        pdf_sections.extract_sections(b'pdf')


def test_pdf_preview_groups_pages_after_clear_headings(monkeypatch):
    from backend.services import pdf_sections
    class Page:
        def __init__(self, text): self.text = text
        def extract_text(self): return self.text
    class Reader:
        is_encrypted = False
        pages = [Page('Opening'), Page('Chapter 1\nBeginning'), Page('Continued here'), Page('Chapter 2\nNext')]
        def __init__(self, stream): pass
    monkeypatch.setattr(pdf_sections, 'PdfReader', Reader)
    sections = pdf_sections.extract_sections(b'pdf')
    assert [section['title'] for section in sections] == ['Page 1', 'Chapter 1', 'Chapter 2']
    assert sections[1]['text'] == 'Chapter 1\nBeginning\n\nContinued here'


def test_pdf_preview_splits_an_overlong_group_without_dropping_pages(monkeypatch):
    from backend.services import pdf_sections
    class Page:
        def __init__(self, text): self.text = text
        def extract_text(self): return self.text
    class Reader:
        is_encrypted = False
        pages = [Page('Chapter 1\n' + 'x' * 120000), Page('y' * 120000)]
        def __init__(self, stream): pass
    monkeypatch.setattr(pdf_sections, 'PdfReader', Reader)
    sections = pdf_sections.extract_sections(b'pdf')
    assert len(sections) == 2 and sections[1]['title'] == 'Page 2 (continued)'
    assert sections[0]['text'] == Reader.pages[0].text and sections[1]['text'] == Reader.pages[1].text


def test_pdf_preview_does_not_group_across_unreadable_pages(monkeypatch):
    from backend.services import pdf_sections
    class Page:
        def __init__(self, text): self.text = text
        def extract_text(self): return self.text
    class Reader:
        is_encrypted = False
        pages = [Page('Chapter 1\nBeginning'), Page(''), Page('Later page')]
        def __init__(self, stream): pass
    monkeypatch.setattr(pdf_sections, 'PdfReader', Reader)
    preview = pdf_sections.extract_preview(b'pdf')
    assert preview['skipped_pages'] == [2]
    assert len(preview['sections']) == 2
    assert preview['sections'][1]['title'] == 'Page 3'


@pytest.mark.parametrize('skipped', [None, [2, 2], [True], [0], [1001], [3, 2]])
def test_pdf_preview_rejects_invalid_skipped_page_metadata(monkeypatch, skipped):
    from fastapi import HTTPException
    from backend.services import imports
    monkeypatch.setattr(imports, 'isolated_import_request', lambda *args: {
        'sections': [{'title': 'Page 1', 'text': 'Text'}], 'skipped_pages': skipped})
    with pytest.raises(HTTPException, match='invalid page information'):
        imports.parse_pdf_preview(b'not used')


def test_whole_text_novel_batches_persist_in_order_and_remain_analyzable(client):
    from uuid import uuid4
    novel=client.post('/api/novels',json={'title':'Original sample novel'}).json()
    base=f"/api/novels/{novel['id']}"
    source=''.join(f'Chapter {i}\n“Lantern {i},” Mira said.\n\n' for i in range(1,46))
    preview=client.post(base+'/text-preview',files={'file':('novel.txt',source.encode(),'text/plain')})
    assert preview.status_code==200,preview.text
    sections=preview.json()['sections'];assert len(sections)==45
    assert ''.join(section['text'] for section in sections)==source
    created=[]
    for start in range(0,len(sections),20):
        chapters=[{'number':start+i+1,'title':item['title'],'text':item['text']} for i,item in enumerate(sections[start:start+20])]
        key=str(uuid4());result=client.post(base+'/chapters/batch',json={'chapters':chapters},headers={'Idempotency-Key':key})
        assert result.status_code==201,result.text
        assert client.post(base+'/chapters/batch',json={'chapters':chapters},headers={'Idempotency-Key':key}).json()==result.json()
        created.extend(result.json())
    saved=client.get(base+'/chapters').json()
    assert [chapter['number'] for chapter in saved]==list(range(1,46))
    assert ''.join(chapter['text'] for chapter in saved)==source
    for chapter in (created[0],created[-1]):
        result=client.post(f"/api/chapters/{chapter['id']}/analyze")
        assert result.status_code==200,result.text
    assert [character['name'] for character in client.get(base+'/characters').json()]==['Mira']
