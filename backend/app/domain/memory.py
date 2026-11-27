from typing import Protocol

from pydantic import BaseModel


class MemoryEdit(BaseModel):
    old: str
    new: str


class MemoryEditError(ValueError):
    """Said to the model as a retry, or to the user as a 422."""


class MemoryStore(Protocol):
    """One Brand's Memory."""

    def get(self) -> str: ...

    def edit(self, old: str, new: str) -> str: ...


def capped(text: str, max_chars: int) -> str:
    text = text.strip()
    if len(text) > max_chars:
        raise MemoryEditError(
            f'Memory would be {len(text)} characters, over the {max_chars} cap: merge or '
            'remove rules first.'
        )
    return text


def edited(text: str, old: str, new: str, max_chars: int) -> str:
    """Empty `old` appends `new` as a line, empty `new` deletes `old`; `old` must occur once."""
    old, new = old.strip(), new.strip()
    if not old and not new:
        raise MemoryEditError('Give the text to replace, the new text, or both.')
    if not old:
        return capped(f'{text.rstrip()}\n{new}', max_chars)
    count = text.count(old)
    if count != 1:
        where = 'is not in' if count == 0 else f'occurs {count} times in'
        raise MemoryEditError(f'"{old}" {where} the Memory; quote it exactly, once.')
    lines = text.replace(old, new).splitlines()
    return capped('\n'.join(line for line in lines if line.strip()), max_chars)
