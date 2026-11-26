import re
from collections import Counter
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlsplit

MAX_VARIABLES = 40
MAX_COLOURS = 15
MAX_FONTS = 8

STYLE_VARIABLE_WORDS = re.compile(
    r'colou?r|bg|background|foreground|accent|primary|secondary|brand|button|btn|font'
)
LIBRARY_PREFIXES = ('--tw-', '--swiper-', '--bs-', '--plyr-', '--pswp-')
NOT_A_FAMILY = re.compile(
    r'^([\d.]+[a-z%]*|normal|italic|oblique|bold|bolder|lighter|uppercase|lowercase|capitalize|none)$'
)
NOT_BRAND_FONT = re.compile(r'emoji|icon|glyph|mono|menlo|consolas|courier')
GENERIC_FONTS = {
    'serif', 'sans-serif', 'monospace', 'cursive', 'fantasy', 'system-ui', '-apple-system',
    'blinkmacsystemfont', 'inherit', 'initial', 'unset', 'revert', 'ui-sans-serif',
    'ui-serif', 'ui-monospace', 'emoji', 'math',
}  # fmt: skip

HEX = re.compile(r'#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})\b')
RGB_FUNCTION = re.compile(
    r'rgba?\(\s*(\d{1,3})[\s,]+(\d{1,3})[\s,]+(\d{1,3})\s*(?:[,/]\s*([\d.]+%?))?\)'
)
RGB_TRIPLET = re.compile(r'^\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*$')
VARIABLE = re.compile(r'(--[\w-]+)\s*:\s*([^;{}]+)')
FONT_FAMILY = re.compile(r'font-family\s*:\s*([^;{}]+)', re.IGNORECASE)
FONT_FACE_BLOCK = re.compile(r'@font-face\s*{[^}]*}', re.IGNORECASE)
FONT_FACE = re.compile(r'@font-face\s*{[^}]*?font-family\s*:\s*([^;}]+)', re.IGNORECASE)


@dataclass(frozen=True)
class StyleHints:
    theme_color: str | None = None
    colour_variables: list[tuple[str, str]] = field(default_factory=list)
    """`(name, hex)` of CSS variables whose name suggests a Brand colour."""
    font_variables: list[tuple[str, str]] = field(default_factory=list)
    colours: list[tuple[str, int]] = field(default_factory=list)
    """`(hex, uses)`, most used first."""
    fonts: list[tuple[str, int]] = field(default_factory=list)
    """`(family, uses)`, most used first."""
    font_faces: list[str] = field(default_factory=list)
    """Families the page loads itself, with `@font-face` or Google Fonts."""


def extract_style_hints(
    css_texts: list[str], font_urls: list[str], theme_color: str | None
) -> StyleHints:
    css = '\n'.join(css_texts)
    colour_variables: list[tuple[str, str]] = []
    font_variables: list[tuple[str, str]] = []
    for name, value in VARIABLE.findall(css):
        if name.startswith(LIBRARY_PREFIXES) or not STYLE_VARIABLE_WORDS.search(name.lower()):
            continue
        if hex_value := to_hex(value):
            colour_variables.append((name, hex_value))
        elif 'font' in name.lower() and (family := first_family(value)):
            font_variables.append((name, family))

    colours = Counter(
        hex_value
        for match in [*HEX.finditer(css), *RGB_FUNCTION.finditer(css)]
        if (hex_value := to_hex(match.group()))
    )
    used_css = FONT_FACE_BLOCK.sub('', css)
    fonts = Counter(
        family for value in FONT_FAMILY.findall(used_css) if (family := first_family(value))
    )
    font_faces = [family for value in FONT_FACE.findall(css) if (family := first_family(value))]
    font_faces += [family for url in font_urls for family in google_font_families(url)]

    return StyleHints(
        theme_color=to_hex(theme_color) if theme_color else None,
        colour_variables=list(dict.fromkeys(colour_variables))[:MAX_VARIABLES],
        font_variables=list(dict.fromkeys(font_variables))[:MAX_VARIABLES],
        colours=colours.most_common(MAX_COLOURS),
        fonts=fonts.most_common(MAX_FONTS),
        font_faces=list(dict.fromkeys(font_faces)),
    )


def to_hex(value: str) -> str | None:
    """`#abc`, `rgb(…)` or a Shopify triplet `18, 18, 18` as `#aabbcc`; None if see-through."""
    value = value.strip().lower()
    if HEX.fullmatch(value):
        digits = value[1:]
        if len(digits) in (3, 4):
            digits = ''.join(c * 2 for c in digits)
        if len(digits) == 8 and int(digits[6:], 16) < 128:
            return None
        return f'#{digits[:6]}'
    if match := RGB_FUNCTION.fullmatch(value):
        alpha = match.group(4)
        if alpha and opacity(alpha) < 0.5:
            return None
        channels = match.groups()[:3]
    elif match := RGB_TRIPLET.fullmatch(value):
        channels = match.groups()
    else:
        return None
    if any(int(c) > 255 for c in channels):
        return None
    return '#' + ''.join(f'{int(c):02x}' for c in channels)


def opacity(alpha: str) -> float:
    return float(alpha[:-1]) / 100 if alpha.endswith('%') else float(alpha)


def first_family(value: str) -> str | None:
    for part in value.replace('!important', '').split(','):
        family = part.strip().strip('\'"').strip()
        lower = family.lower()
        if not family or 'var(' in family or lower in GENERIC_FONTS:
            continue
        if '(' in family or NOT_A_FAMILY.match(lower) or NOT_BRAND_FONT.search(lower):
            return None
        return family
    return None


def google_font_families(url: str) -> list[str]:
    """`…?family=Playfair+Display:wght@400&family=Inter` → `['Playfair Display', 'Inter']`."""
    parts = urlsplit(url)
    if not parts.netloc.endswith('fonts.googleapis.com'):
        return []
    families = parse_qs(parts.query).get('family', [])
    return [name.split(':')[0].strip() for value in families for name in value.split('|')]
