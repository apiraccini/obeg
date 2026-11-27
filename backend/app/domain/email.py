from typing import Annotated, Any, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from app.domain.design_system import ButtonStyle, Font

type Theme = Literal['light', 'dark']

SAFE_SCHEMES = ('https://', 'http://', 'mailto:')


def safe_url(url: str) -> str:
    if not url.lower().startswith(SAFE_SCHEMES):
        raise ValueError('Links must start with https://, http:// or mailto:.')
    return url


type Url = Annotated[str, AfterValidator(safe_url)]

type SectionKind = Literal['subject', 'preheader', 'hero', 'text', 'button', 'offer', 'image']

type ColourRef = Annotated[
    str,
    Field(
        description='A Colour role ("background", "text", "primary", "accent", '
        '"button_background", "button_text"), the name of an extra Design system colour, or a '
        'hex code like "#1a2b3c" only when the user asked for a colour outside the Design system.'
    ),
]


class Fields(BaseModel):
    """Required but nullable, as strict tool schemas need; `extra='forbid'` keeps the field
    models of different kinds apart."""

    model_config = ConfigDict(extra='forbid')


class LineFields(Fields):
    text: str = Field(description='One line; subject lines under 60 characters.')


class HeroFields(Fields):
    headline: str
    subheading: str | None
    image_id: str | None = Field(description='Id of a Brand image, or null for no image.')
    button_label: str | None
    button_url: Url | None = Field(description="Null: the Brand's website.")
    background: ColourRef


class TextFields(Fields):
    heading: str | None
    body: str = Field(
        description='Plain text; blank lines between paragraphs, **bold** and [label](url) '
        'links allowed.'
    )
    align: Literal['left', 'center']


class ButtonFields(Fields):
    label: str
    url: Url | None = Field(description="Null: the Brand's website.")
    colour: ColourRef


class OfferFields(Fields):
    headline: str
    discount_text: str = Field(description='The offer itself, e.g. "30% off everything".')
    code: str | None = Field(description='Discount code, or a placeholder like [CODE].')
    expiry: str | None = Field(description='e.g. "Ends Sunday", or a placeholder like [END DATE].')
    background: ColourRef


class ImageFields(Fields):
    image_id: str = Field(description='Id of a Brand image.')
    link_url: Url | None
    caption: str | None


FIELDS: dict[SectionKind, type[Fields]] = {
    'subject': LineFields,
    'preheader': LineFields,
    'hero': HeroFields,
    'text': TextFields,
    'button': ButtonFields,
    'offer': OfferFields,
    'image': ImageFields,
}

SINGLE_KINDS: set[SectionKind] = {'subject', 'preheader'}
"""Kinds an Email holds at most once; they show in the inbox, not in the body."""


def section_id_for(kind: str, requested: str) -> str:
    """A subject or preheader is always id'd by its kind."""
    return kind if kind in SINGLE_KINDS else requested


class Section(BaseModel):
    id: str
    kind: SectionKind
    rationale: str
    fields: dict[str, Any]
    """Validated against `FIELDS[kind]` but kept as a dict, so the renderer reads complete and
    partial (streaming) Sections the same way."""

    @model_validator(mode='after')
    def fields_match_kind(self) -> Self:
        self.fields = FIELDS[self.kind].model_validate(self.fields).model_dump()
        return self


class EmailStyle(Fields):
    """How this Email departs from the Design system; null follows the Design system."""

    theme: Theme | None
    heading_font: Font | None
    body_font: Font | None
    button: ButtonStyle | None
    show_logo: bool = Field(description='False hides the header with the logo.')
    footer_note: str | None = Field(
        description='Replaces the footer line "You are receiving this email from <Brand>."; null: '
        "the Brand's own line."
    )
    unsubscribe_label: str | None = Field(description='Label of the unsubscribe link.')


def design_system_style() -> EmailStyle:
    return EmailStyle(
        theme=None,
        heading_font=None,
        body_font=None,
        button=None,
        show_logo=True,
        footer_note=None,
        unsubscribe_label=None,
    )


class Email(BaseModel):
    style: EmailStyle = Field(default_factory=design_system_style)
    style_rationale: str | None = None
    sections: list[Section] = []

    @model_validator(mode='after')
    def sections_are_unique(self) -> Self:
        ids = [s.id for s in self.sections]
        if len(set(ids)) < len(ids):
            raise ValueError('Section ids must be unique.')
        for kind in SINGLE_KINDS:
            if sum(s.kind == kind for s in self.sections) > 1:
                raise ValueError(f'An Email has at most one {kind}.')
        return self

    def section(self, kind: SectionKind) -> Section | None:
        return next((s for s in self.sections if s.kind == kind), None)

    def section_by_id(self, section_id: str) -> Section | None:
        return next((s for s in self.sections if s.id == section_id), None)

    @property
    def body(self) -> list[Section]:
        return [s for s in self.sections if s.kind not in SINGLE_KINDS]
