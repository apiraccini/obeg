"""Read Brand sources as Learning will, without the model, and save the readings to check by eye.

Usage, from backend/: uv run python -m scripts.read_source <url or file> [...]
Writes `reading.md` and the screenshots to `data/samples/<host or file name>/`.
"""

import asyncio
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from app import browser
from app.config import get_settings
from app.readers.base import ReadError
from app.readers.document import DocumentReading, read_document
from app.readers.page import ParsedPage
from app.readers.styles import StyleHints
from app.readers.website import WebsiteReading, read_website

OUT_DIR = get_settings().data_dir / 'samples'


def page_lines(page: ParsedPage) -> list[str]:
    return [
        f'title: {page.title}',
        f'description: {page.description}',
        f'language: {page.language} | site name: {page.site_name}',
        f'organization: {page.organization}',
        f'social: {", ".join(page.social_links) or "-"}',
    ]


def style_lines(styles: StyleHints) -> list[str]:
    return [
        '## Style hints',
        f'theme colour: {styles.theme_color}',
        f'colour variables: {styles.colour_variables}',
        f'font variables: {styles.font_variables}',
        f'colours: {styles.colours}',
        f'fonts: {styles.fonts}',
        f'font faces: {styles.font_faces}',
    ]


def website_report(reading: WebsiteReading) -> str:
    page = reading.page
    lines = [
        f'# {reading.url}',
        *page_lines(page),
        f'warnings: {"; ".join(reading.warnings) or "-"}',
        '',
        *style_lines(reading.styles),
        '',
        f'## Images ({len(page.images)})',
        *(f'- {i.hint} {i.width or "?"}px {i.url} | {i.alt}' for i in page.images),
        '',
        f'## Text ({len(page.text)} chars)',
        page.text,
        '',
        f'## Footer ({len(page.footer_text)} chars)',
        page.footer_text,
    ]
    return '\n'.join(lines)


def document_report(reading: DocumentReading) -> str:
    lines = [
        f'# {reading.name}',
        *(page_lines(reading.page) if reading.page else []),
        f'screenshots: {len(reading.screenshots)}',
        f'warnings: {"; ".join(reading.warnings) or "-"}',
        '',
        *style_lines(reading.styles),
        '',
        f'## Text ({len(reading.text)} chars)',
        reading.text,
    ]
    return '\n'.join(lines)


async def read_one(source: str) -> str:
    start = time.perf_counter()
    path = Path(source)
    try:
        if path.is_file():
            reading = await read_document(path.name, path.read_bytes())
            out = OUT_DIR / path.name.replace('.', '_')
            report, screenshots = document_report(reading), reading.screenshots
        else:
            async with httpx.AsyncClient() as http:
                reading = await read_website(source, http)
            out = OUT_DIR / urlsplit(reading.url).netloc
            report = website_report(reading)
            screenshots = [reading.screenshot] if reading.screenshot else []
    except ReadError as e:
        return f'{source}: FAILED: {e}'
    out.mkdir(parents=True, exist_ok=True)
    (out / 'reading.md').write_text(report)
    for old in out.glob('screenshot*.png'):
        old.unlink()
    for i, shot in enumerate(screenshots, 1):
        name = 'screenshot.png' if len(screenshots) == 1 else f'screenshot-{i:02d}.png'
        (out / name).write_bytes(shot)
    seconds = time.perf_counter() - start
    return f'{source}: {seconds:.1f}s, {len(screenshots)} screenshots -> {out}'


async def main(sources: list[str]) -> None:
    async with browser.shared:
        for line in await asyncio.gather(*(read_one(source) for source in sources)):
            print(line)


if __name__ == '__main__':
    asyncio.run(main(sys.argv[1:]))
