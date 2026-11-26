"""The document reader on small real files: LiteParse runs for real, Chrome is replaced except
in the sandbox test."""

import re
import shutil
import struct
import zlib
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from liteparse import ParseError, ParseResult, ParseTimeoutError

from app.config import Settings, get_settings
from app.readers import document
from app.readers.base import ReadError
from app.readers.browser import RenderedPage, render_page
from app.readers.document import (
    argb_to_hex,
    clean_markdown,
    font_family,
    image_media_type,
    read_document,
    sandboxed,
    screenshot_dpi,
)
from tests.helpers import real_chrome

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent / 'fixtures'


def png(width: int, height: int) -> bytes:
    """A solid red PNG, built by hand."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
        )

    rows = b''.join(b'\x00' + b'\xc8\x10\x2e' * width for _ in range(height))
    header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    return (
        b'\x89PNG\r\n\x1a\n'
        + chunk(b'IHDR', header)
        + chunk(b'IDAT', zlib.compress(rows))
        + chunk(b'IEND', b'')
    )


def png_size(data: bytes) -> tuple[int, int]:
    return struct.unpack('>II', data[16:24])


async def read_fixture(name: str) -> document.DocumentReading:
    return await read_document(name, (FIXTURES / name).read_bytes())


@pytest.fixture
def rendered(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, tuple[int, int]]]:
    """Chrome replaced: records the email it was given and its window."""
    calls: list[tuple[str, tuple[int, int]]] = []

    async def render(url: str, window: tuple[int, int]) -> RenderedPage:
        calls.append((Path(url.removeprefix('file://')).read_text(), window))
        return RenderedPage(screenshot=b'png', html='')

    monkeypatch.setattr(document, 'render_page', render)
    return calls


async def test_pdf_gives_markdown_page_screenshots_and_style_hints() -> None:
    reading = await read_fixture('guideline.pdf')
    assert reading.text.startswith('# Caffè Lento brand guidelines')
    assert 'Primary red HEX #C8102E' in reading.text
    assert '## Voice' in reading.text
    assert [png_size(shot) for shot in reading.screenshots] == [(833, 469)] * 3  # 600x338 pt
    assert '#c8102e' in [hex_value for hex_value, _ in reading.styles.colours]
    assert [family for family, _ in reading.styles.fonts] == ['LiberationSerif']
    assert (reading.page, reading.warnings) == (None, [])


@pytest.mark.parametrize(
    ('owner', 'limit', 'value', 'warning'),
    [
        (get_settings(), 'document_max_pages', 2, 'Only the first 2 of 3 pages were read.'),
        (document, 'MAX_TEXT_CHARS', 40, 'Only the first 40 characters of text were read.'),
    ],
)
async def test_documents_past_a_limit_are_cut_with_a_warning(
    monkeypatch: pytest.MonkeyPatch, owner: object, limit: str, value: int, warning: str
) -> None:
    monkeypatch.setattr(owner, limit, value)
    reading = await read_fixture('guideline.pdf')
    assert reading.warnings == [warning]
    assert '## Voice' not in reading.text
    assert len(reading.screenshots) == min(value, 3)


@pytest.mark.skipif(not shutil.which('soffice'), reason='LibreOffice not installed')
async def test_office_file_is_converted_without_font_hints() -> None:
    reading = await read_fixture('note.docx')
    assert reading.text == '# Fog Away launch notes\n\nPlay hard. Sleep hard.'
    assert len(reading.screenshots) == 1
    assert '#6626b3' in [hex_value for hex_value, _ in reading.styles.colours]
    assert reading.styles.fonts == []


async def test_an_image_is_kept_as_it_is() -> None:
    image = png(600, 400)
    reading = await read_document('Ad.PNG', image)
    assert (reading.text, reading.screenshots) == ('', [image])


async def test_email_text_styles_and_sandboxed_screenshot(
    rendered: list[tuple[str, tuple[int, int]]], settings: Settings
) -> None:
    reading = await read_fixture('email.html')
    assert reading.text.splitlines()[:3] == [
        '# Your slow Sunday starts here',
        'We roasted a new batch on Tuesday. Brew it slowly; it rewards patience.',
        '[Brew the new batch]',
    ]
    assert 'Caffè Lento S.r.l. · Via Roma 1, Bologna ·' in reading.text
    assert reading.screenshots == [b'png']
    [(written, window)] = rendered
    assert window == settings.email_source_window
    assert written.startswith('<!DOCTYPE html>')
    head = written[written.index('<head>') : written.index('</head>')]
    assert 'Content-Security-Policy' in head
    assert reading.page is not None
    assert reading.page.social_links == ['https://instagram.com/caffelento']
    assert reading.styles.colours[0][0] == '#c8102e'
    assert [family for family, _ in reading.styles.fonts] == ['Lora']


async def test_an_email_that_cannot_render_is_read_without_screenshot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def render(url: str, window: tuple[int, int]) -> RenderedPage:
        raise ReadError('The website did not load within 30 s.')

    monkeypatch.setattr(document, 'render_page', render)
    reading = await read_fixture('email.html')
    assert reading.screenshots == []
    assert reading.warnings == [
        '"email.html" could not be rendered; it was read without a screenshot.'
    ]


async def test_an_undeclared_western_email_is_decoded(
    rendered: list[tuple[str, tuple[int, int]]],
) -> None:
    reading = await read_document('old.html', '<p>Caffè, più gusto</p>'.encode('cp1252'))
    assert reading.text == 'Caffè, più gusto'


@pytest.mark.parametrize(
    ('name', 'data', 'message'),
    [
        ('brand.xlsx', b'x', 'not a supported document'),
        ('brand.pdf', b'', 'is empty'),
        ('brand.pdf', b'x' * 20_000_001, 'over 20 MB'),
        ('brand.pdf', b'%PDF-1.4 broken', 'Could not read "brand.pdf"'),
        ('notes.docx', b'not a zip', 'not a real DOCX file'),
        ('logo.png', b'GIF89a', 'not a PNG, JPEG or WebP image'),
        (
            'logo.png',
            b'\x89PNG\r\n\x1a\n' + b'x' * 10_000_000,
            'images up to 10 MB',
        ),
        ('big.html', b'<p>x</p>' * 70_000, 'too large for an email'),
        ('blank.html', b'<html><body> </body></html>', 'no readable text'),
    ],
)
async def test_unreadable_files_raise_read_error(name: str, data: bytes, message: str) -> None:
    with pytest.raises(ReadError, match=message):
        await read_document(name, data)


@pytest.mark.parametrize(
    ('error', 'message'),
    [
        (ParseTimeoutError('slow', source='x', timeout=120), 'took more than 120 s'),
        (ParseError('LibreOffice is not installed'), 'needs LibreOffice'),
        (ParseError('The file is password protected'), 'password-protected'),
        (ParseError('PDFium: bad xref'), 'the file may be damaged'),
    ],
)
async def test_liteparse_errors_become_user_messages(
    monkeypatch: pytest.MonkeyPatch, error: ParseError, message: str
) -> None:
    class FailingLiteParse:
        def __init__(self, **options: Any) -> None:
            pass

        def __enter__(self) -> FailingLiteParse:
            return self

        def __exit__(self, *exc: object) -> None:
            pass

        def parse(self, path: Path) -> ParseResult:
            raise error

    monkeypatch.setattr(document, 'LiteParse', FailingLiteParse)
    with pytest.raises(ReadError, match=message):
        await read_document('brand.pdf', b'%PDF-1.4')


@pytest.mark.parametrize(
    ('data', 'media_type'),
    [
        (png(1, 1), 'image/png'),
        (b'\xff\xd8\xff\xe0', 'image/jpeg'),
        (b'RIFF\x00\x00\x00\x00WEBPVP8 ', 'image/webp'),
        (b'<svg', None),
    ],
)
def test_image_media_type(data: bytes, media_type: str | None) -> None:
    assert image_media_type(data) == media_type


@pytest.mark.parametrize(
    ('font_name', 'family'),
    [
        ('ABCDEF+BioSans-Bold', 'BioSans'),
        ('Arial-BoldMT', 'Arial'),
        ('Calibri,Bold', 'Calibri'),
        ('BebasNeue', 'BebasNeue'),
        ('ABCDEF+', None),
    ],
)
def test_font_family_from_pdf_font_names(font_name: str, family: str | None) -> None:
    assert font_family(font_name) == family


@pytest.mark.parametrize(
    ('argb', 'hex_value'),
    [('ffE10600', '#e10600'), ('40e10600', None), ('e10600', None)],
    ids=['opaque', 'see-through', 'not argb'],
)
def test_argb_to_hex(argb: str, hex_value: str | None) -> None:
    assert argb_to_hex(argb) == hex_value


@pytest.mark.parametrize(
    ('markdown', 'cleaned'),
    [('```text\n\n```\n\n-----\n\n```text\n```', ''), ('# Title\n\n```text\n```', '# Title')],
)
def test_clean_markdown_drops_empty_blocks(markdown: str, cleaned: str) -> None:
    assert clean_markdown(markdown) == cleaned


@pytest.mark.parametrize(('side', 'dpi'), [(842, 100), (14400, 10), (0, 100)])
def test_huge_pages_render_at_a_lower_dpi(side: float, dpi: float) -> None:
    pages = [SimpleNamespace(width=side, height=side / 2)] if side else []
    assert screenshot_dpi(cast(ParseResult, SimpleNamespace(pages=pages))) == dpi


@pytest.mark.parametrize(
    'html',
    [
        '<script>x()</script><html><head></head><body><p>Hi</p></body></html>',
        '<p onclick="x()" ONLOAD="x()">Hi</p><iframe src="http://10.0.0.1/"></iframe>',
        '<base href="http://10.0.0.1/"><object data="x"></object><embed src="x"><p>Hi</p>',
    ],
    ids=['script before head', 'handlers and frames', 'base, object, embed'],
)
def test_the_sandbox_removes_active_content(html: str) -> None:
    out = sandboxed(html).lower()
    assert 'hi</p>' in out and 'content-security-policy' in out
    assert not re.search(r'<(script|iframe|base|object|embed)|\son\w+=', out)


@real_chrome
async def test_the_sandbox_blocks_scripts_and_redirects(tmp_path: Path) -> None:
    html = (
        '<html><head><meta http-equiv="refresh" content="0; url=https://example.com/">'
        '<title>email</title></head><body><p id="p">static</p>'
        '<script>document.getElementById("p").textContent = "ran" + "-js"</script>'
        '</body></html>'
    )
    assert 'refresh' not in sandboxed(html)
    page = tmp_path / 'email.html'
    page.write_text(sandboxed(html))
    rendered = await render_page(page.as_uri(), window=(400, 300))
    assert '<p id="p">static</p>' in rendered.html
    assert 'ran-js' not in rendered.html
