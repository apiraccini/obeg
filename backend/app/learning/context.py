"""The text the Learning agent reads: its sources and Design system, pages and style hints."""

import json

from app.config import get_settings
from app.domain.brand import Brand
from app.domain.design_system import SourceKind, sourced_values
from app.learning.state import LearnState
from app.readers.styles import StyleHints
from app.readers.website import WebsiteReading

KIND_LABELS: dict[SourceKind, str] = {
    'website': 'website',
    'brand_guideline': "Brand guideline (the Brand's own rules)",
    'document': 'document (one example of the look and voice, not rules)',
}


def describe_sources(state: LearnState) -> str:
    settings = get_settings()
    lines = []
    for s in state.sources:
        status = 'new' if s.new else 'learned before'
        if s.error:
            status = f'could not be read: {s.error}'
        if s.is_website:
            lines.append(f'- Website {s.ref} ({status})')
        else:
            pages = f'{s.pages} page{"s" * (s.pages != 1)}' if s.pages else 'unread'
            preview = f' Starts: {json.dumps(s.preview, ensure_ascii=False)}' if s.preview else ''
            lines.append(f'- "{s.ref}": {KIND_LABELS[s.kind]}, {pages} ({status}).{preview}')
    budget = settings.learning_max_pages
    lines.append(
        f'Budget this Turn: {budget} pages beyond each homepage, '
        f'{settings.learning_document_pages_per_call} document pages per read_document call.'
    )
    return '\n'.join(lines)


def describe_brand(brand: Brand) -> str:
    rows = sourced_values(brand.design_system) | sourced_values(brand.details, 'details')
    lines = [
        f'{path} [{n["source"]}, {n.get("ref") or "?"}]: '
        + json.dumps(n['value'], ensure_ascii=False)
        for path, n in rows.items()
    ]
    logo = brand.design_system.logo.value if brand.design_system.logo else None
    for image in brand.images:
        role = 'logo' if image.id == logo else image.origin
        lines.append(f'image {image.id} ({role}): {json.dumps(image.label, ensure_ascii=False)}')
    return '\n'.join(lines) or 'Empty: nothing learned yet.'


def page_summary(reading: WebsiteReading, text_chars: int) -> str:
    page = reading.page
    org = page.organization
    meta = {
        'title': page.title,
        'description': page.description,
        'language': page.language,
        'site name': page.site_name,
        'organization': org.name,
        'address': org.address,
        'social links': ', '.join(page.social_links),
    }
    sections = ['## Page\n' + '\n'.join(f'{k}: {v}' for k, v in meta.items() if v)]
    if hints := style_hints(reading.styles):
        sections.append(f'## Style hints (exact values from the code)\n{hints}')
    if page.links:
        sections.append('## Links\n' + '\n'.join(f'- {t}: {u}' for t, u in page.links))
    if page.images:
        lines = [f'- [{c.hint}] {c.width or "?"}px {c.url} alt="{c.alt}"' for c in page.images]
        sections.append('## Image candidates\n' + '\n'.join(lines))
    sections.append(f'## Text\n{page.text[:text_chars] or "(no text: read the screenshot)"}')
    if page.footer_text:
        sections.append(f'## Footer\n{page.footer_text}')
    return '\n\n'.join(sections)


def style_hints(styles: StyleHints) -> str:
    rows = {
        'theme colour': styles.theme_color,
        'colour variables': ', '.join(f'{n} {v}' for n, v in styles.colour_variables),
        'font variables': ', '.join(f'{n} {v}' for n, v in styles.font_variables),
        'most used colours (count)': ', '.join(f'{c} ({n})' for c, n in styles.colours),
        'most used fonts (count)': ', '.join(f'{f} ({n})' for f, n in styles.fonts),
        'fonts loaded': ', '.join(styles.font_faces),
    }
    return '\n'.join(f'{key}: {value}' for key, value in rows.items() if value)
