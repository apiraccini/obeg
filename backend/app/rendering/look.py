"""How an Email looks for a Brand: the Design system resolved into concrete colours and fonts."""

import base64
import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass

from app.domain.brand import Brand, BrandImage
from app.domain.colour import HEX, contrast, most_readable
from app.domain.design_system import ColourRole, Font
from app.domain.email import EmailStyle, Theme, design_system_style

type CropLoader = Callable[[str], bytes | None]
"""The bytes of a stored crop of the Brand, by image id."""

NEAR_BLACK = '#111111'
NEAR_WHITE = '#f7f7f7'
BODY_TEXT_CONTRAST = 4.5
LARGE_TEXT_CONTRAST = 3.0
VISIBLE_FILL_CONTRAST = 1.5
DEFAULT_FONT = 'Helvetica, Arial, sans-serif'
CORNER_RADIUS = {'square': '0', 'rounded': '6px', 'pill': '999px'}


@dataclass(frozen=True)
class LookImage:
    url: str
    alt_text: str


@dataclass(frozen=True)
class Look:
    brand_name: str
    theme: Theme
    language: str
    colours: dict[str, str]
    """Colour roles and extra colour names (lower case), as hex."""
    heading_font: str
    body_font: str
    button_radius: str
    button_outline: bool
    button_uppercase: bool
    show_logo: bool
    logo: LookImage | None
    images: dict[str, LookImage]
    website_url: str | None
    company_name: str | None
    postal_address: str | None
    social_links: list[str]
    footer_note: str
    unsubscribe_label: str
    web_fonts: list[str]

    @property
    def background(self) -> str:
        return self.colours['background']

    @property
    def text(self) -> str:
        return self.colours['text']

    def colour(self, ref: object, default: ColourRole = 'primary') -> str:
        """A Colour role, an extra colour name or a hex code; anything else is `default`."""
        if isinstance(ref, str):
            if HEX.fullmatch(ref):
                return ref.lower()
            if (key := ref.strip().lower()) in self.colours:
                return self.colours[key]
        return self.colours[default]

    def text_on(self, background: str) -> str:
        """Body text colour readable on `background`, preferring the Brand's own."""
        for candidate in (self.text, self.background):
            if contrast(candidate, background) >= BODY_TEXT_CONTRAST:
                return candidate
        return most_readable(background, [NEAR_BLACK, NEAR_WHITE])

    def stands_out(self, fill: str, on: str | None = None) -> bool:
        return contrast(fill, on or self.background) >= VISIBLE_FILL_CONTRAST

    def button_fill_on(self, background: str) -> str:
        fill = self.colours['button_background']
        return fill if self.stands_out(fill, background) else self.text_on(background)

    def heading_on(self, background: str) -> str:
        """The primary colour when it reads as large text on `background`."""
        primary = self.colours['primary']
        if contrast(primary, background) >= LARGE_TEXT_CONTRAST:
            return primary
        return self.text_on(background)


def look_for(
    brand: Brand, style: EmailStyle | None = None, *, inline_crops: CropLoader | None = None
) -> Look:
    """The Email `style` overrides the Design system. A theme other than the palette's swaps
    background and text; primary, accent and button colours stay. Text falls back to near-black
    or near-white when it would be hard to read, and a button that would vanish into the
    background takes the text colour."""
    style = style or design_system_style()
    ds = brand.design_system
    labelled: Theme = ds.theme.value if ds.theme else 'light'
    roles = {role: c.value.hex for role, c in ds.colours.items()}
    light = labelled == 'light'
    background = roles.get('background', '#ffffff' if light else NEAR_BLACK)
    text = roles.get('text', '#222222' if light else NEAR_WHITE)
    own_theme: Theme = (
        'light' if contrast(background, '#000000') >= contrast(background, '#ffffff') else 'dark'
    )
    wanted = style.theme or labelled
    if wanted != own_theme:
        background, text = text, background
    if contrast(text, background) < BODY_TEXT_CONTRAST:
        text = most_readable(background, [NEAR_BLACK, NEAR_WHITE])
    primary = roles.get('primary', text)
    button_background = roles.get('button_background', primary)
    if contrast(button_background, background) < VISIBLE_FILL_CONTRAST:
        button_background = text
    button_text = roles.get('button_text', '')
    if not button_text or contrast(button_text, button_background) < LARGE_TEXT_CONTRAST:
        candidates = [NEAR_BLACK, NEAR_WHITE, button_text or text]
        button_text = most_readable(button_background, candidates)
    colours = {name: c.value.hex for name, c in ds.extra_colours.items()} | {
        'background': background,
        'text': text,
        'primary': primary,
        'accent': roles.get('accent', primary),
        'button_background': button_background,
        'button_text': button_text,
    }

    images = {
        image.id: LookImage(url=src, alt_text=image.alt_text)
        for image in brand.images
        if (src := image_src(brand.id, image, inline_crops))
    }
    button = style.button or (ds.button_style.value if ds.button_style else None)
    heading_font = style.heading_font or (ds.heading_font.value if ds.heading_font else None)
    body_font = style.body_font or (ds.body_font.value if ds.body_font else None)
    details = brand.details
    brand_name = details.company_name.value if details.company_name else brand.name
    return Look(
        brand_name=brand_name,
        theme=wanted,
        language=ds.voice.language.value if ds.voice.language else 'en',
        colours=colours,
        heading_font=font_stack(heading_font),
        body_font=font_stack(body_font),
        button_radius=CORNER_RADIUS[button.corner] if button else '6px',
        button_outline=button is not None and button.fill == 'outline',
        button_uppercase=button is not None and button.text_case == 'uppercase',
        show_logo=style.show_logo,
        logo=images.get(ds.logo.value) if ds.logo else None,
        images=images,
        website_url=str(details.website_url.value) if details.website_url else None,
        company_name=details.company_name.value if details.company_name else None,
        postal_address=details.postal_address.value if details.postal_address else None,
        social_links=[str(u) for u in details.social_links.value] if details.social_links else [],
        footer_note=style.footer_note
        or (details.footer_note.value if details.footer_note else None)
        or f'You are receiving this email from {brand_name}.',
        unsubscribe_label=style.unsubscribe_label
        or (details.unsubscribe_label.value if details.unsubscribe_label else None)
        or 'Unsubscribe',
        web_fonts=list(
            dict.fromkeys(f.web_font_url for f in (heading_font, body_font) if f and f.web_font_url)
        ),
    )


def image_src(brand_id: str, image: BrandImage, inline: CropLoader | None) -> str | None:
    """A crop is served by the app, or inlined from `inline` in the HTML that is sent; None
    when its file is gone."""
    if image.url is not None:
        return str(image.url)
    if inline is None:
        return f'/api/brands/{brand_id}/images/{image.id}.png'
    png = inline(image.id)
    return f'data:image/png;base64,{base64.b64encode(png).decode()}' if png else None


def font_stack(font: Font | None) -> str:
    if font is None:
        return DEFAULT_FONT
    family = re.sub(r'[\'";{}<>]', '', font.family).strip()
    fallback = re.sub(r'[;{}<>]', '', font.fallback).strip() or DEFAULT_FONT
    return f"'{family}', {fallback}" if family else fallback


def fingerprint(brand: Brand) -> str:
    """Changes exactly when the Brand's Emails would render differently."""
    look = json.dumps(
        asdict(look_for(brand)),
        default=lambda image: image.model_dump(mode='json'),
        sort_keys=True,
    )
    return hashlib.sha1(look.encode()).hexdigest()[:12]
