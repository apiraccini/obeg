import asyncio
import re
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from bs4 import BeautifulSoup, Doctype, UnicodeDammit
from liteparse import LiteParse, ParseError, ParseResult, ParseTimeoutError

from app.browser import render_html
from app.config import get_settings
from app.readers.base import ReadError
from app.readers.page import ParsedPage, parse_page
from app.readers.styles import MAX_COLOURS, MAX_FONTS, StyleHints, extract_style_hints

MAX_TEXT_CHARS = 30_000

PDF_SUFFIXES = {'.pdf'}
IMAGE_SUFFIXES = {'.png', '.jpg', '.jpeg', '.webp'}
OFFICE_SUFFIXES = {'.docx', '.pptx', '.odt', '.odp'}
HTML_SUFFIXES = {'.html', '.htm'}
UPLOAD_SUFFIXES = PDF_SUFFIXES | IMAGE_SUFFIXES | OFFICE_SUFFIXES | HTML_SUFFIXES
SUPPORTED = 'a PDF, an image (PNG, JPEG, WebP), a Word or PowerPoint file, or an HTML email'

ACTIVE_TAGS = ['script', 'iframe', 'frame', 'object', 'embed', 'base']

# No scripts, frames or local files; remote images, styles and fonts still load.
EMAIL_HEAD = (
    '<meta charset="utf-8">'
    '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
    "img-src https: http: data:; style-src 'unsafe-inline' https: http:; "
    'font-src https: http: data:">'
)


@dataclass(frozen=True)
class DocumentReading:
    name: str
    text: str
    screenshots: list[bytes]
    styles: StyleHints
    page: ParsedPage | None = None
    """HTML emails only."""
    warnings: list[str] = field(default_factory=list)
    page_texts: list[str] = field(default_factory=list)
    """Text per page, matching `screenshots` when the document has them."""

    @property
    def page_count(self) -> int:
        return max(len(self.page_texts), len(self.screenshots), 1)


def check_upload(name: str, data: bytes) -> None:
    if Path(name).suffix.lower() not in UPLOAD_SUFFIXES:
        raise ReadError(f'"{name}" is not a supported document; upload {SUPPORTED}.')
    if not data:
        raise ReadError(f'"{name}" is empty.')
    if len(data) > (limit := get_settings().max_file_bytes):
        raise ReadError(f'"{name}" is too large to read (over {limit // 1_000_000} MB).')


async def read_document(name: str, data: bytes) -> DocumentReading:
    check_upload(name, data)
    suffix = Path(name).suffix.lower()
    if suffix in HTML_SUFFIXES:
        return await read_email(name, data)
    if suffix in IMAGE_SUFFIXES:
        return read_image(name, data)
    return await asyncio.to_thread(read_with_liteparse, name, suffix, data)


def read_image(name: str, data: bytes) -> DocumentReading:
    """Sent as it is: LiteParse would resize it by its DPI metadata (ADR 0006)."""
    if image_media_type(data) is None:
        raise ReadError(f'"{name}" is not a PNG, JPEG or WebP image.')
    if len(data) > (limit := get_settings().max_image_bytes):
        raise ReadError(f'"{name}" is too large (images up to {limit // 1_000_000} MB).')
    return DocumentReading(name=name, text='', screenshots=[data], styles=StyleHints())


def image_media_type(data: bytes) -> str | None:
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if data.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'image/webp'
    return None


def read_with_liteparse(name: str, suffix: str, data: bytes) -> DocumentReading:
    if suffix in OFFICE_SUFFIXES and not data.startswith(b'PK\x03\x04'):
        raise ReadError(f'"{name}" is not a real {suffix[1:].upper()} file, or it is damaged.')
    with tempfile.TemporaryDirectory(prefix='obeg-document-') as tmp:
        path = Path(tmp) / f'document{suffix}'  # never a path from the upload's name
        path.write_bytes(data)
        dpi = (
            screenshot_dpi(parse(name, path, dpi=None))
            if suffix in PDF_SUFFIXES
            else get_settings().document_dpi
        )
        result = parse(name, path, dpi=dpi)

    warnings = []
    if result.total_pages > (max_pages := get_settings().document_max_pages):
        warnings.append(f'Only the first {max_pages} of {result.total_pages} pages were read.')
    text = clean_markdown(result.text)
    if len(text) > MAX_TEXT_CHARS:
        warnings.append(f'Only the first {MAX_TEXT_CHARS:,} characters of text were read.')
    pages = sorted(result.pages, key=lambda page: page.page_num)
    shots = sorted(result.screenshots or [], key=lambda shot: shot.page_num)
    return DocumentReading(
        name=name,
        text=text[:MAX_TEXT_CHARS],
        screenshots=[shot.image_bytes for shot in shots],
        styles=text_style_hints(result, with_fonts=suffix not in OFFICE_SUFFIXES),
        warnings=warnings,
        page_texts=[clean_markdown(page.markdown or page.text) for page in pages],
    )


def screenshot_dpi(probe: ParseResult) -> float:
    largest = max((max(page.width, page.height) for page in probe.pages), default=0)
    settings = get_settings()
    dpi = settings.document_dpi
    return min(dpi, 72 * settings.document_max_screenshot_side / largest) if largest else dpi


def parse(name: str, path: Path, dpi: float | None) -> ParseResult:
    settings = get_settings()
    try:
        with LiteParse(
            ocr_enabled=False,
            output_format='markdown',
            image_mode='off',
            keep_headers_footers=True,
            extract_screenshots=dpi is not None,
            extract_text_metadata=True,
            dpi=dpi or settings.document_dpi,
            max_pages=settings.document_max_pages,
            pool_size=1,
            parse_timeout=settings.document_timeout_seconds,
            quiet=True,
        ) as parser:
            return parser.parse(path)
    except ParseTimeoutError as e:
        seconds = settings.document_timeout_seconds
        raise ReadError(f'Reading "{name}" took more than {seconds:g} s.') from e
    except ParseError as e:
        detail = str(e).lower()
        if 'libreoffice is not installed' in detail:
            message = f'"{name}" needs LibreOffice, which is not installed; upload it as a PDF.'
        elif 'password' in detail:
            message = f'"{name}" is password-protected; upload a copy without a password.'
        else:
            message = f'Could not read "{name}"; the file may be damaged.'
        raise ReadError(message) from e


def clean_markdown(text: str) -> str:
    text = re.sub(r'```\w*\s*```', '', text).strip()
    return text if re.search(r'\w', text) else ''


def text_style_hints(result: ParseResult, with_fonts: bool) -> StyleHints:
    fonts: Counter[str] = Counter()
    colours: Counter[str] = Counter()
    for page in result.pages:
        for item in page.text_items:
            chars = len(item.text.strip())
            if with_fonts and item.font_name and (family := font_family(item.font_name)):
                fonts[family] += chars
            if item.fill_color and (hex_value := argb_to_hex(item.fill_color)):
                colours[hex_value] += chars
    return StyleHints(
        colours=[(hex_value, n) for hex_value, n in colours.most_common(MAX_COLOURS) if n],
        fonts=[(family, n) for family, n in fonts.most_common(MAX_FONTS) if n],
    )


def font_family(font_name: str) -> str | None:
    """`ABCDEF+Arial-BoldMT` → `Arial`."""
    family = re.split(r'[-,]', font_name.split('+')[-1])[0].strip().removesuffix('MT')
    return family or None


def argb_to_hex(argb: str) -> str | None:
    if not re.fullmatch(r'[0-9a-fA-F]{8}', argb) or int(argb[:2], 16) < 128:
        return None
    return f'#{argb[2:].lower()}'


async def read_email(name: str, data: bytes) -> DocumentReading:
    if len(data) > (limit := get_settings().max_html_bytes):
        raise ReadError(f'"{name}" is too large for an email (over {limit // 1000} KB).')
    page, safe_html = await asyncio.to_thread(parse_email, data)
    if not page.text:
        raise ReadError(f'"{name}" has no readable text; is it an HTML email?')
    warnings: list[str] = []
    screenshots: list[bytes] = []
    try:
        rendered = await render_html(safe_html, get_settings().email_source_window)
        screenshots.append(rendered.screenshot)
    except ReadError:
        warnings.append(f'"{name}" could not be rendered; it was read without a screenshot.')

    text = '\n'.join(part for part in (page.text, page.footer_text) if part)
    return DocumentReading(
        name=name,
        text=text,
        page_texts=[text],
        screenshots=screenshots,
        styles=extract_style_hints(page.inline_css, page.stylesheet_urls, page.theme_color),
        page=page,
        warnings=warnings,
    )


def parse_email(data: bytes) -> tuple[ParsedPage, str]:
    dammit = UnicodeDammit(data, is_html=True, user_encodings=['utf-8', 'windows-1252'])
    html = dammit.unicode_markup or ''
    return parse_page(html, base_url=''), sandboxed(html)


def sandboxed(html: str) -> str:
    """Active content is removed, as the policy cannot cover markup placed before it.

    The policy goes inside `<head>`, after any doctype, so the email keeps standards mode.
    """
    soup = BeautifulSoup(html, 'html.parser')
    for tag in soup.find_all(ACTIVE_TAGS):
        tag.decompose()
    for tag in soup.find_all('meta', attrs={'http-equiv': re.compile('refresh', re.IGNORECASE)}):
        tag.decompose()
    for tag in soup.find_all(True):
        for name in [a for a in tag.attrs if a.lower().startswith('on')]:
            del tag[name]
    head = soup.head
    if head is None:
        head = soup.new_tag('head')
        if soup.html is not None:
            soup.html.insert(0, head)
        else:
            after_doctype = next(
                (i + 1 for i, node in enumerate(soup.contents) if isinstance(node, Doctype)), 0
            )
            soup.insert(after_doctype, head)
    for tag in reversed(BeautifulSoup(EMAIL_HEAD, 'html.parser').contents):
        head.insert(0, tag)
    return str(soup)
