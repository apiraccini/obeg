"""Sections to email HTML (ADR 0002, 0007): tables and inline CSS, 600 px wide.

Preview mode marks each Section with `data-section-id` and highlights placeholders such as
[END DATE]; send mode is the HTML the user downloads.
"""

import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

from jinja2 import Environment, PackageLoader, select_autoescape
from markupsafe import Markup, escape

from app.domain.brand import Brand
from app.domain.colour import blend
from app.domain.email import SAFE_SCHEMES, Email, SectionKind
from app.rendering.look import CropLoader, Look, look_for

PLACEHOLDER = re.compile(r'\[[A-Z][A-Z0-9 _/-]*\](?!\()')
LINK = re.compile(r'\[([^\]]+)\]\(([^)\s]+)\)')
BOLD = re.compile(r'\*\*(.+?)\*\*')
PARAGRAPH_BREAK = re.compile(r'\n\s*\n')
PLACEHOLDER_HINT = 'A placeholder: fill it in, or tell the agent the value.'
PLACEHOLDER_STYLE = 'background-color:#fff3a3;color:#111111;border-radius:3px;padding:0 2px;'
SOCIAL_NAMES = {
    'instagram': 'Instagram',
    'facebook': 'Facebook',
    'tiktok': 'TikTok',
    'youtube': 'YouTube',
    'x': 'X',
    'twitter': 'X',
    'linkedin': 'LinkedIn',
    'pinterest': 'Pinterest',
}

env = Environment(
    loader=PackageLoader('app.rendering'),
    autoescape=select_autoescape(['j2']),
    trim_blocks=True,
    lstrip_blocks=True,
)


def social_name(url: str) -> str:
    host = urlsplit(url).hostname or url
    label = host.removeprefix('www.').split('.')[0]
    return SOCIAL_NAMES.get(label, label.capitalize())


env.filters['social_name'] = social_name


def is_safe(url: object) -> bool:
    return isinstance(url, str) and url.lower().startswith(SAFE_SCHEMES)


def render_email(
    email: Email, brand: Brand, *, preview: bool, crops: CropLoader | None = None
) -> str:
    """`crops` is given for the HTML that is sent, so stored crops are inlined in it."""
    look = look_for(brand, email.style, inline_crops=None if preview else crops)
    subject, preheader = email.section('subject'), email.section('preheader')
    sections = Markup('\n').join(
        render_section(look, s.id, s.kind, s.fields, preview=preview) for s in email.body
    )
    return env.get_template('email.html.j2').render(
        look=look,
        preview=preview,
        subject=subject.fields['text'] if subject else look.brand_name,
        preheader=preheader.fields['text'] if preheader else '',
        sections=sections,
        line=blend(look.background, look.text, 0.15),
    )


def render_section(
    look: Look, section_id: str, kind: SectionKind, fields: Mapping[str, Any], *, preview: bool
) -> Markup:
    """One body Section as a table row; `fields` may be partial while the model is still
    writing them, and missing fields render as nothing."""
    if kind in ('subject', 'preheader'):
        return Markup('')

    def t(text: object) -> Markup:
        escaped = escape(text if isinstance(text, str) else '')
        if not preview:
            return escaped
        return Markup(
            PLACEHOLDER.sub(
                lambda m: (
                    f'<mark class="obeg-placeholder" title="{PLACEHOLDER_HINT}" '
                    f'style="{PLACEHOLDER_STYLE}">'
                    f'{m.group(0)}</mark>'
                ),
                str(escaped),
            )
        )

    def rich(text: object) -> Markup:
        def link(m: re.Match[str]) -> str:
            label, url = m.group(1), m.group(2)
            if not is_safe(Markup(url).unescape()):
                return label
            return f'<a href="{url}" style="color:{look.heading_on(look.background)};">{label}</a>'

        html = BOLD.sub(r'<strong>\1</strong>', LINK.sub(link, str(t(text))))
        paragraphs = [p.strip() for p in PARAGRAPH_BREAK.split(html) if p.strip()]
        return Markup('').join(
            Markup('<p style="margin:0 0 14px;">{}</p>').format(Markup(p.replace('\n', '<br>')))
            for p in paragraphs
        )

    def link(url: object) -> str:
        return str(url) if is_safe(url) else look.website_url or '#'

    inner = env.get_template(f'{kind}.html.j2').render(
        look=look, f=fields, t=t, rich=rich, link=link, safe=is_safe
    )
    marker = Markup(' data-section-id="{}" tabindex="0"').format(section_id) if preview else ''
    return Markup('<tr{}><td style="padding:0;">{}</td></tr>').format(marker, Markup(inner))


def preview_section(
    brand: Brand, email: Email, section_id: str, kind: SectionKind, fields: Mapping[str, Any]
) -> str:
    """One Section's preview HTML in the Email's current theme; `fields` may be partial."""
    return str(render_section(look_for(brand, email.style), section_id, kind, fields, preview=True))
