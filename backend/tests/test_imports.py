from ebooklib import epub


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
