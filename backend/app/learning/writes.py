"""From the agent's entries to checked Writes: refs resolved, images loaded or cropped, fonts."""

import asyncio
import hashlib
from collections.abc import Awaitable
from typing import Any

import httpx

from app.browser import crop
from app.config import get_settings
from app.domain.design_system import Font, SourceTag
from app.learning.changes import DesignSystemChanges, ImageEntry, Write, current, outranks
from app.learning.checks import loads_as_image
from app.learning.state import YOU, LearnState
from app.readers.base import ReadError
from app.readers.fonts import with_web_font


def ref_source(state: LearnState, ref: str, path: str, problems: list[str]) -> SourceTag | None:
    if ref == YOU:
        if state.message.strip():
            return 'correction'
        problems.append(f'{path}: "you" is only for what the user said in this chat.')
        return None
    source = state.read_refs.get(ref)
    if source is None:
        problems.append(
            f'{path}: ref "{ref}" was not read this Turn; cite a page URL you viewed, '
            f'"<document> p.<n>" you read, or "you".'
        )
        return None
    if source.rejected:
        problems.append(f'{path}: "{source.ref}" was rejected; learn nothing from it.')
        return None
    return source.kind


async def image_writes(
    state: LearnState, changes: DesignSystemChanges, problems: list[str]
) -> list[Write]:
    """Removals, then new images: candidates must load, crops are shot and stored."""
    ids = {image.id for image in state.brand.images}
    logo = state.brand.design_system.logo
    writes: list[Write] = []
    for image_id in changes.remove_images:
        if image_id not in ids:
            problems.append(f'There is no Brand image "{image_id}".')
        elif logo and logo.value == image_id:
            problems.append(f'"{image_id}" is the logo; set another logo before removing it.')
        elif not state.message.strip():
            problems.append('Removing an image needs a message from the user.')
        else:
            writes.append(Write(f'images.{image_id}', None, 'correction', YOU))
            ids.discard(image_id)

    pending: list[tuple[ImageEntry, SourceTag, dict[str, Any], Awaitable[bool | str]]] = []
    for entry in changes.images:
        source = ref_source(state, entry.ref, 'images', problems)
        if source is None:
            continue
        if entry.url:
            if entry.url not in state.candidates:
                problems.append(f'{entry.url} is not an image candidate of a page you viewed.')
                continue
            image = {'id': new_image_id(entry.url), 'url': entry.url, 'origin': 'website'}
            pending.append((entry, source, image, loads_as_image(entry.url, state.http)))
        elif entry.selector:
            page = state.read_refs.get(entry.ref)
            if page is None or not page.is_website:
                problems.append(f'Crop {entry.selector!r} from a page URL you viewed.')
                continue
            image = {'id': new_image_id(f'{entry.ref}#{entry.selector}'), 'origin': 'crop'}
            pending.append((entry, source, image, save_crop(state, entry, image['id'])))
        else:
            problems.append(f'Image "{entry.label}": give a candidate url or a selector to crop.')

    outcomes = await asyncio.gather(*(check for *_, check in pending))
    for (entry, source, image, _), outcome in zip(pending, outcomes, strict=True):
        if outcome is not True:
            problems.append(outcome or f'{entry.url} does not load as an image.')
            continue
        value = image | {'label': entry.label, 'alt_text': entry.alt_text, 'ref': entry.ref}
        writes.append(Write(f'images.{image["id"]}', value, source, entry.ref))
        ids.add(image['id'])
        if entry.is_logo:
            held = current(state.brand, 'logo')
            if held and not outranks(source, held['source']):
                problems.append(
                    f'The logo is held by a {held["source"]}; a {source} cannot change it.'
                )
            else:
                writes.append(Write('logo', image['id'], source, entry.ref))
    if len(ids) > (limit := get_settings().max_brand_images):
        problems.append(f'Keep at most {limit} Brand images; remove some first.')
    return writes


def new_image_id(key: str) -> str:
    """Stable across re-learns, so the logo reference survives."""
    return 'img-' + hashlib.sha1(key.encode()).hexdigest()[:8]


async def save_crop(state: LearnState, entry: ImageEntry, image_id: str) -> bool | str:
    try:
        png = await crop(entry.ref, entry.selector or '')
    except ReadError as e:
        return str(e)
    state.files.save_image(state.brand.id, image_id, png)
    return True


async def resolve_font_writes(writes: list[Write], http: httpx.AsyncClient) -> list[Write]:
    resolved = []
    for write in writes:
        if write.path in ('heading_font', 'body_font'):
            font = await with_web_font(Font.model_validate(write.value), http)
            write = Write(
                write.path, font.model_dump(mode='json') if font else None, write.source, write.ref
            )
        resolved.append(write)
    return resolved
