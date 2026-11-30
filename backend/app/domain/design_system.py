from datetime import datetime
from typing import Annotated, Any, Literal, get_args

from pydantic import BaseModel, Field, StringConstraints
from pydantic.json_schema import SkipJsonSchema

type SourceKind = Literal['document', 'website', 'brand_guideline']
type SourceTag = SourceKind | Literal['correction']

type ColourRole = Literal[
    'background', 'text', 'primary', 'accent', 'button_background', 'button_text'
]

COLOUR_ROLES: tuple[str, ...] = get_args(ColourRole.__value__)

type Hex = Annotated[str, StringConstraints(pattern=r'^#[0-9a-fA-F]{6}$', to_lower=True)]


class Sourced[T](BaseModel):
    value: T
    source: SourceTag
    ref: str | None = None
    """The exact place it came from: a page URL, `guideline.pdf p.4`, or `you`."""
    updated_at: datetime


class Colour(BaseModel):
    hex: Hex
    usage_note: str = Field(description='Where the Brand uses this colour, e.g. "sale banners".')


class Font(BaseModel):
    family: str = Field(description='The Brand font, e.g. "Playfair Display".')
    fallback: str = Field(description='Email-safe CSS fallback stack, e.g. "Georgia, serif".')
    web_font_url: SkipJsonSchema[str | None] = None
    """Set by code, never by the model: a stylesheet that loads the font where email clients
    allow web fonts (Apple Mail, iOS); others show the fallback."""


class ButtonStyle(BaseModel):
    corner: Literal['square', 'rounded', 'pill']
    fill: Literal['solid', 'outline']
    text_case: Literal['uppercase', 'as_written']


class PunctuationEmoji(BaseModel):
    habits: str = Field(description='e.g. "exclamation marks in headlines, no ellipses".')
    emoji: Literal['never', 'sometimes', 'often']


class Voice(BaseModel):
    tone_words: Sourced[list[str]] | None = None
    description: Sourced[str] | None = None
    dos: Sourced[list[str]] | None = None
    donts: Sourced[list[str]] | None = None
    person: Sourced[str] | None = None
    formality: Sourced[Literal['formal', 'neutral', 'casual']] | None = None
    sentence_style: Sourced[str] | None = None
    words_used: Sourced[list[str]] | None = None
    words_avoided: Sourced[list[str]] | None = None
    punctuation_emoji: Sourced[PunctuationEmoji] | None = None
    example_phrases: Sourced[list[str]] | None = None
    cta_examples: Sourced[list[str]] | None = None
    language: Sourced[str] | None = None


class DesignSystem(BaseModel):
    theme: Sourced[Literal['light', 'dark']] | None = None
    colours: dict[ColourRole, Sourced[Colour]] = {}
    extra_colours: dict[str, Sourced[Colour]] = {}
    heading_font: Sourced[Font] | None = None
    body_font: Sourced[Font] | None = None
    logo: Sourced[str] | None = Field(default=None, description='Id of a Brand image.')
    button_style: Sourced[ButtonStyle] | None = None
    imagery_note: Sourced[str] | None = None
    voice: Voice = Voice()


def sourced_values(model: BaseModel, prefix: str = '') -> dict[str, dict[str, Any]]:
    """Every `Sourced` value in `model`, as JSON, by dotted path."""
    found: dict[str, dict[str, Any]] = {}

    def walk(path: str, node: Any) -> None:
        if not isinstance(node, dict):
            return
        if {'value', 'source'} <= node.keys():
            found[path] = node
            return
        for key, child in node.items():
            walk(f'{path}.{key}' if path else key, child)

    walk(prefix, model.model_dump(mode='json', exclude_none=True))
    return found
