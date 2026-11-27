from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.api.brands import get_brand
from app.api.deps import MemoryDep
from app.domain.brand import Brand
from app.domain.memory import MemoryEditError

router = APIRouter(prefix='/api/brands/{brand_id}/memory', tags=['memory'])


class Memory(BaseModel):
    text: str
    max_chars: int


class NewMemory(BaseModel):
    text: str


@router.get('')
def read_memory(brand: Annotated[Brand, Depends(get_brand)], memory: MemoryDep) -> Memory:
    return Memory(text=memory.get(brand.id), max_chars=memory.max_chars)


@router.put('')
def write_memory(
    new: NewMemory, brand: Annotated[Brand, Depends(get_brand)], memory: MemoryDep
) -> Memory:
    try:
        text = memory.put(brand.id, new.text)
    except MemoryEditError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
    return Memory(text=text, max_chars=memory.max_chars)
