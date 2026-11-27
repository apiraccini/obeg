"""What the model reports for one source: the Design system without source tags.

Fields are required but nullable (null: the source does not show it), as strict mode needs.
"""

from typing import Literal

from pydantic import BaseModel, Field

from app.domain.design_system import ButtonStyle, Colour, Font, PunctuationEmoji


class RoleColours(BaseModel):
    """At most one colour per Colour role."""

    background: Colour | None = Field(description='Main background of an Email.')
    text: Colour | None = Field(description='Body text; readable on the background.')
    primary: Colour | None = Field(description='The Brand colour: headlines, highlights.')
    accent: Colour | None = Field(description='A second Brand colour for details, if any.')
    button_background: Colour | None = Field(description='Fill of call-to-action buttons.')
    button_text: Colour | None = Field(description='Label on buttons; readable on their fill.')


class NamedColour(Colour):
    name: str = Field(description='Short name, e.g. "sale yellow".')


class VoiceExtraction(BaseModel):
    tone_words: list[str] | None = Field(description='3-5 adjectives, e.g. "deadpan".')
    description: str | None = Field(description='Two or three sentences on how the Brand writes.')
    dos: list[str] | None = Field(description='Writing rules to follow, short imperatives.')
    donts: list[str] | None = Field(description='Writing rules to avoid, short imperatives.')
    person: str | None = Field(description='How the Brand speaks, e.g. "we, to you".')
    formality: Literal['formal', 'neutral', 'casual'] | None
    sentence_style: str | None = Field(description='e.g. "short punchy fragments".')
    words_used: list[str] | None = Field(description='Words or slang the Brand favours.')
    words_avoided: list[str] | None = Field(description='Words the Brand avoids or bans.')
    punctuation_emoji: PunctuationEmoji | None
    example_phrases: list[str] | None = Field(
        description='3-5 phrases copied verbatim from the source that sound most like the Brand.'
    )
    cta_examples: list[str] | None = Field(description='Button labels copied verbatim.')
    language: str | None = Field(description='BCP 47 code of the language it writes in.')


class Extraction(BaseModel):
    brand_shown: str | None = Field(
        description='The brand this source itself is from, as it names itself (logo, sender, '
        'footer), even if that is not the Brand you were told; null if the source never says.'
    )
    notes: str = Field(
        description='One or two sentences for the user: what this source showed, and any '
        'conflict you resolved and how.'
    )
    theme: Literal['light', 'dark'] | None = Field(description='Light or dark backgrounds overall.')
    colours: RoleColours
    extra_colours: list[NamedColour] = Field(description='Other Brand colours; may be empty.')
    heading_font: Font | None
    body_font: Font | None
    button_style: ButtonStyle | None
    imagery_note: str | None = Field(description='What the Brand photography looks like.')
    voice: VoiceExtraction
    company_name: str | None = Field(description='Legal or trading name, for the footer.')
    postal_address: str | None = Field(description='Postal address, for the footer.')
    footer_note: str | None = Field(
        description='"You are receiving this email from <Brand>." translated into the language '
        'this source writes in; null only when that language is English.'
    )
    unsubscribe_label: str | None = Field(
        description='"Unsubscribe" translated into the language this source writes in; null only '
        'when that language is English.'
    )


class ImageChoice(BaseModel):
    index: int = Field(description='Index of the image candidate.')
    label: str = Field(description='What it shows, e.g. "logo", "lifestyle: runner on beach".')
    alt_text: str = Field(description="Alt text in the Brand's language.")


class WebsiteExtraction(Extraction):
    images: list[ImageChoice] = Field(
        description='Up to 12 candidates worth showing in an Email: logo, lifestyle and product '
        'photos. Skip icons, payment logos and menu thumbnails.'
    )
    logo_index: int | None = Field(description='Index of the logo candidate, if one is there.')
