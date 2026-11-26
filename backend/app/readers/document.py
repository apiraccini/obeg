import asyncio
import re
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from bs4 import BeautifulSoup, Doctype, UnicodeDammit
from liteparse import LiteParse, ParseError, ParseResult, ParseTimeoutError

from app.readers.base import ReadError
from app.readers.browser import render_page
from app.readers.page import ParsedPage, parse_page
from app.readers.styles import MAX_COLOURS, MAX_FONTS, StyleHints, extract_style_hints

MAX_FILE_BYTES = 20_000_000
MAX_IMAGE_BYTES = 10_000_000
MAX_HTML_BYTES = 500_000
MAX_PAGES = 20
MAX_TEXT_CHARS = 30_000
DPI = 100
MAX_SCREENSHOT_SIDE = 2000
TIMEOUT_SECONDS = 120
EMAIL_WINDOW = (800, 3000)

PDF_SUFFIXES = {'.pdf'}
IMAGE_SUFFIXES = {'.png', '.jpg', '.jpeg', '.webp'}
OFFICE_SUFFIXES = {'.docx', '.pptx', '.odt', '.odp'}
HTML_SUFFIXES = {'.html', '.htm'}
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


def check_upload(name: str, data: bytes) -> None:
    if (
        Path(name).suffix.lower()
        not in PDF_SUFFIXES | IMAGE_SUFFIXES | OFFICE_SUFFIXES | HTML_SUFFIXES
    ):
        raise ReadError(f'"{name}" is not a supported document; upload {SUPPORTED}.')
    if not data:
        raise ReadError(f'"{name}" is empty.')
    if len(data) > MAX_FILE_BYTES:
        raise ReadError(f'"{name}" is too large to read (over {MAX_FILE_BYTES // 1_000_000} MB).')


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
    if len(data) > MAX_IMAGE_BYTES:
        raise ReadError(f'"{name}" is too large (images up to {MAX_IMAGE_BYTES // 1_000_000} MB).')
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
        dpi = screenshot_dpi(parse(name, path, dpi=None)) if suffix in PDF_SUFFIXES else DPI
        result = parse(name, path, dpi=dpi)

    warnings = []
    if result.total_pages > MAX_PAGES:
        warnings.append(f'Only the first {MAX_PAGES} of {result.total_pages} pages were read.')
    text = clean_markdown(result.text)
    if len(text) > MAX_TEXT_CHARS:
        warnings.append(f'Only the first {MAX_TEXT_CHARS:,} characters of text were read.')
    return DocumentReading(
        name=name,
        text=text[:MAX_TEXT_CHARS],
        screenshots=[shot.image_bytes for shot in result.screenshots or []],
        styles=text_style_hints(result, with_fonts=suffix not in OFFICE_SUFFIXES),
        warnings=warnings,
    )


def screenshot_dpi(probe: ParseResult) -> float:
    largest = max((max(page.width, page.height) for page in probe.pages), default=0)
    return min(DPI, 72 * MAX_SCREENSHOT_SIDE / largest) if largest else DPI


def parse(name: str, path: Path, dpi: float | None) -> ParseResult:
    try:
        with LiteParse(
            ocr_enabled=False,
            output_format='markdown',
            image_mode='off',
            keep_headers_footers=True,
            extract_screenshots=dpi is not None,
            extract_text_metadata=True,
            dpi=dpi or DPI,
            max_pages=MAX_PAGES,
            pool_size=1,
            parse_timeout=TIMEOUT_SECONDS,
            quiet=True,
        ) as parser:
            return parser.parse(path)
    except ParseTimeoutError as e:
        raise ReadError(f'Reading "{name}" took more than {TIMEOUT_SECONDS} s.') from e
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
    if len(data) > MAX_HTML_BYTES:
        raise ReadError(f'"{name}" is too large for an email (over {MAX_HTML_BYTES // 1000} KB).')
    page, safe_html = await asyncio.to_thread(parse_email, data)
    if not page.text:
        raise ReadError(f'"{name}" has no readable text; is it an HTML email?')
    warnings: list[str] = []
    screenshots: list[bytes] = []
    with tempfile.TemporaryDirectory(prefix='obeg-email-') as tmp:
        path = Path(tmp) / 'email.html'
        path.write_text(safe_html, encoding='utf-8')
        try:
            screenshots.append((await render_page(path.as_uri(), window=EMAIL_WINDOW)).screenshot)
        except ReadError:
            warnings.append(f'"{name}" could not be rendered; it was read without a screenshot.')

    return DocumentReading(
        name=name,
        text='\n'.join(part for part in (page.text, page.footer_text) if part),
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
