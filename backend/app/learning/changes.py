"""What `update_design_system` takes, and how its entries become Brand values (ADR 0003, 0009).

Entries are flattened into `Write`s by dotted path; applying writes is pure, so a rejected
source's writes can be dropped by replaying the others on the Brand from the start of the Turn.
"""

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, HttpUrl

from app.domain.brand import Brand, BrandDetails, BrandImage
from app.domain.design_system import (
    ButtonStyle,
    ColourRole,
    DesignSystem,
    Hex,
    PunctuationEmoji,
    SourceTag,
)

RANK: dict[SourceTag, int] = {'document': 0, 'website': 1, 'brand_guideline': 2, 'correction': 3}


def outranks(new: SourceTag, old: SourceTag) -> bool:
    return RANK[new] >= RANK[old]


class Ref(BaseModel):
    ref: str = Field(
        description='Where it comes from: a page URL you viewed, "<document> p.<n>" you read '
        'this Turn, or "you" for what the user said in this chat.'
    )


class ThemeEntry(Ref):
    value: Literal['light', 'dark']


class ColourEntry(Ref):
    hex: Hex
    usage_note: str = Field(description='Where the Brand uses it, e.g. "sale banners".')


class NamedColourEntry(ColourEntry):
    name: str = Field(description='Short name, e.g. "sale yellow".')


class FontEntry(Ref):
    family: str = Field(description='The Brand font, e.g. "Playfair Display".')
    fallback: str = Field(description='Email-safe CSS fallback stack, e.g. "Georgia, serif".')


class ButtonStyleEntry(ButtonStyle, Ref):
    pass


class TextEntry(Ref):
    value: str


class ListEntry(Ref):
    value: list[str]


class FormalityEntry(Ref):
    value: Literal['formal', 'neutral', 'casual']


class PunctuationEntry(PunctuationEmoji, Ref):
    pass


class LinksEntry(Ref):
    value: list[HttpUrl]


class ImageEntry(Ref):
    url: str | None = Field(
        default=None, description='An image candidate URL listed for the page you cite.'
    )
    selector: str | None = Field(
        default=None,
        description='CSS selector of an element to crop from the page you cite; only when there '
        'is no image file, such as an inline SVG logo.',
    )
    label: str = Field(description='What it shows, e.g. "logo", "lifestyle: runner on beach".')
    alt_text: str = Field(description="Alt text in the Brand's language.")
    is_logo: bool = Field(
        default=False, description="True for the Brand's logo or wordmark; set it on one image."
    )


class VoiceChanges(BaseModel):
    tone_words: ListEntry | None = Field(None, description='3-5 adjectives, e.g. "deadpan".')
    description: TextEntry | None = Field(None, description='Two or three sentences on it.')
    dos: ListEntry | None = Field(None, description='Writing rules, short imperatives.')
    donts: ListEntry | None = Field(None, description='What to avoid, short imperatives.')
    person: TextEntry | None = Field(None, description='e.g. "we, to you".')
    formality: FormalityEntry | None = None
    sentence_style: TextEntry | None = Field(None, description='e.g. "short punchy fragments".')
    words_used: ListEntry | None = Field(None, description='Words the Brand favours.')
    words_avoided: ListEntry | None = Field(None, description='Words the Brand never uses.')
    punctuation_emoji: PunctuationEntry | None = None
    example_phrases: ListEntry | None = Field(None, description='3-5, copied verbatim.')
    cta_examples: ListEntry | None = Field(None, description='Button labels, copied verbatim.')
    language: TextEntry | None = Field(None, description='BCP 47 code, e.g. "it".')


class DetailsChanges(BaseModel):
    company_name: TextEntry | None = None
    postal_address: TextEntry | None = None
    social_links: LinksEntry | None = None
    footer_note: TextEntry | None = Field(
        None,
        description='"You are receiving this email from <Brand>." in the Brand\'s language; '
        'only when that is not English.',
    )
    unsubscribe_label: TextEntry | None = Field(
        None, description='"Unsubscribe" in the Brand\'s language; only when not English.'
    )


class DesignSystemChanges(BaseModel):
    """Only what changes; everything left out stays as it is."""

    theme: ThemeEntry | None = None
    colours: dict[ColourRole, ColourEntry] = {}
    extra_colours: list[NamedColourEntry] = []
    heading_font: FontEntry | None = None
    body_font: FontEntry | None = None
    button_style: ButtonStyleEntry | None = None
    imagery_note: TextEntry | None = None
    voice: VoiceChanges = VoiceChanges()
    details: DetailsChanges = DetailsChanges()
    images: list[ImageEntry] = Field(default=[], description='Images to add or relabel.')
    remove_images: list[str] = Field(default=[], description='Ids of Brand images to remove.')


@dataclass(frozen=True)
class Entry:
    """One value the agent set, before its ref is checked."""

    path: str
    value: Any
    ref: str


@dataclass(frozen=True)
class Write:
    path: str
    """A Design system path, `details.<field>`, or `images.<id>` (value None removes)."""
    value: Any
    source: SourceTag
    ref: str


def entries(changes: DesignSystemChanges) -> list[Entry]:
    """Every value but images, flattened by path; values as JSON."""
    found: list[Entry] = []

    def add(path: str, entry: Ref | None, value: Any = None) -> None:
        if entry is None:
            return
        if value is None:
            data = entry.model_dump(mode='json', exclude={'ref'})
            value = data.get('value', data)
        if value not in ('', []):
            found.append(Entry(path, value, entry.ref.strip()))

    add('theme', changes.theme)
    for role, colour in changes.colours.items():
        add(f'colours.{role}', colour)
    for colour in changes.extra_colours:
        data = colour.model_dump(mode='json', exclude={'ref', 'name'})
        add(f'extra_colours.{colour_key(colour.name)}', colour, data)
    for name in ('heading_font', 'body_font', 'button_style', 'imagery_note'):
        add(name, getattr(changes, name))
    for name in VoiceChanges.model_fields:
        add(f'voice.{name}', getattr(changes.voice, name))
    for name in DetailsChanges.model_fields:
        add(f'details.{name}', getattr(changes.details, name))
    return found


def colour_key(name: str) -> str:
    return re.sub(r'[\s.]+', ' ', name).strip().lower()


def current(brand: Brand, path: str) -> dict[str, Any] | None:
    """The stored Sourced value at `path`, as JSON."""
    head, _, rest = path.partition('.')
    node: Any = (
        brand.details.model_dump(mode='json')
        if head == 'details'
        else brand.design_system.model_dump(mode='json')
    )
    for key in (rest if head == 'details' else path).split('.'):
        node = node.get(key) if isinstance(node, dict) else None
    return node if isinstance(node, dict) and 'source' in node else None


def apply_writes(brand: Brand, writes: list[Write], now: datetime) -> Brand:
    """Raises `ValidationError` if a value does not fit the Design system."""
    ds = brand.design_system.model_dump(mode='json')
    details = brand.details.model_dump(mode='json')
    images = {image.id: image for image in brand.images}
    for write in writes:
        head, _, rest = write.path.partition('.')
        if head == 'images':
            if write.value is None:
                images.pop(rest, None)
            else:
                images[rest] = BrandImage.model_validate(write.value)
            continue
        target, keys = (
            (details, rest.split('.')) if head == 'details' else (ds, write.path.split('.'))
        )
        node = target
        for key in keys[:-1]:
            node = node.setdefault(key, {})
        node[keys[-1]] = {
            'value': write.value,
            'source': write.source,
            'ref': write.ref,
            'updated_at': now.isoformat(),
        }
    return brand.model_copy(
        update={
            'design_system': DesignSystem.model_validate(ds),
            'details': BrandDetails.model_validate(details),
            'images': list(images.values()),
        }
    )
