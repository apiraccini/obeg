import logging
import re
import threading
from collections.abc import AsyncIterable
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile, status
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, StringConstraints

from app.api.deps import BrandsDep, CostLogDep
from app.config import get_settings
from app.domain.brand import Brand
from app.learning.service import LearningBusyError, NewSource, is_learning, learn
from app.readers.base import ReadError
from app.readers.document import check_upload
from app.readers.fetch import normalise_url

BUSY = 'This Brand is already learning.'

log = logging.getLogger('obeg.api')

router = APIRouter(prefix='/api/brands', tags=['brands'])


_create_lock = threading.Lock()


class NewBrand(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


@router.get('')
def list_brands(repo: BrandsDep) -> list[Brand]:
    return repo.all()


@router.post('', status_code=status.HTTP_201_CREATED)
def create_brand(new: NewBrand, repo: BrandsDep) -> Brand:
    base = re.sub(r'[^a-z0-9]+', '-', new.name.lower()).strip('-') or 'brand'
    with _create_lock:
        brand_id, n = base, 1
        while repo.get(brand_id) is not None:
            n += 1
            brand_id = f'{base}-{n}'
        brand = Brand(id=brand_id, name=new.name, created_at=datetime.now(UTC))
        repo.save(brand)
    return brand


def get_brand(brand_id: str, repo: BrandsDep) -> Brand:
    brand = repo.get(brand_id)
    if brand is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f'No Brand "{brand_id}".')
    return brand


@router.get('/{brand_id}')
def read_brand(brand: Annotated[Brand, Depends(get_brand)]) -> Brand:
    return brand


async def new_sources(
    brand: Annotated[Brand, Depends(get_brand)],
    url: Annotated[str | None, Form()] = None,
    files: Annotated[list[UploadFile] | None, Form()] = None,
    guidelines: Annotated[
        list[str] | None, Form(description='Names of the uploaded files that are Brand guidelines.')
    ] = None,
) -> list[NewSource]:
    """Validated and read before the stream starts, so these errors stay HTTP errors."""
    unprocessable = status.HTTP_422_UNPROCESSABLE_CONTENT
    if is_learning(brand.id):
        raise HTTPException(status.HTTP_409_CONFLICT, BUSY)
    files = files or []
    settings = get_settings()
    if len(files) > settings.max_files:
        raise HTTPException(unprocessable, f'Up to {settings.max_files} files.')
    names = [upload.filename or 'upload' for upload in files]
    if len(set(names)) < len(names):
        raise HTTPException(unprocessable, 'Two files have the same name.')
    guideline_names = set(guidelines or [])
    if unknown := guideline_names - set(names):
        raise HTTPException(unprocessable, f'No uploaded file is named {sorted(unknown)}.')

    try:
        sources = [NewSource(kind='website', ref=normalise_url(url))] if url and url.strip() else []
        for upload, name in zip(files, names, strict=True):
            kind = 'brand_guideline' if name in guideline_names else 'document'
            data = await upload.read(settings.max_file_bytes + 1)
            check_upload(name, data)
            sources.append(NewSource(kind=kind, ref=name, data=data))
    except ReadError as e:
        raise HTTPException(unprocessable, str(e)) from e
    if not sources:
        raise HTTPException(unprocessable, 'Give a website URL or upload a document.')
    return sources


@router.post(
    '/{brand_id}/learn',
    response_class=EventSourceResponse,
    max_body_size=get_settings().max_files * get_settings().max_file_bytes + 1_000_000,
)
async def learn_brand(
    brand_id: str,
    sources: Annotated[list[NewSource], Depends(new_sources)],
    repo: BrandsDep,
    costs: CostLogDep,
) -> AsyncIterable[ServerSentEvent]:
    """One SSE event per Learning event, named by its `type`; failures become `error` events."""
    try:
        async for event in learn(brand_id, sources, repo, costs):
            yield ServerSentEvent(data=event, event=event.type)
    except LearningBusyError:
        yield ServerSentEvent(data={'message': BUSY}, event='error')
    except Exception:
        log.exception('learning stream failed brand=%s', brand_id)
        yield ServerSentEvent(
            data={'message': 'Learning stopped unexpectedly; see the server log.'}, event='error'
        )
