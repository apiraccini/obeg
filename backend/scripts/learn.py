"""Run one Setup Turn for real, printing its steps, reply, Design system and cost.

Usage, from backend/: uv run python -m scripts.learn <brand name> [url] [file ...]
    [--guideline <file name>] [--message "<text>"]
The Brand is created in `data/` if it does not exist; files are uploaded as documents.
"""

import argparse
import asyncio
import json
import re
from datetime import UTC, datetime
from pathlib import Path

from app import browser
from app.domain.brand import Brand
from app.domain.design_system import sourced_values
from app.learning.agent import learning_agent
from app.learning.events import DesignSystemChanged, SetupDone, SetupFailed, Step, TextDelta
from app.learning.service import NewSource, take_setup_turn
from app.storage.stores import get_brand_files, get_brands, get_cost_log


async def main(args: argparse.Namespace) -> None:
    repo = get_brands()
    brand_id = re.sub(r'[^a-z0-9]+', '-', args.brand.lower()).strip('-')
    if repo.get(brand_id) is None:
        repo.save(Brand(id=brand_id, name=args.brand, created_at=datetime.now(UTC)))
    sources = []
    for item in args.sources:
        path = Path(item)
        if path.is_file():
            kind = 'brand_guideline' if path.name in args.guideline else 'document'
            sources.append(NewSource(kind=kind, ref=path.name, data=path.read_bytes()))
        else:
            sources.append(NewSource(kind='website', ref=item))
    async with browser.shared, learning_agent:
        events = take_setup_turn(
            brand_id, sources, args.message, None, repo, get_brand_files(), get_cost_log()
        )
        async for event in events:
            match event:
                case Step(label=label):
                    print(f'  > {label}')
                case TextDelta(text=text):
                    print(text, end='', flush=True)
                case DesignSystemChanged():
                    print('  [design system updated]')
                case SetupDone(turn=turn, brand=brand) | SetupFailed(turn=turn, brand=brand):
                    print(f'\n\n{turn.status} {turn.error or ""}')
                    rows = sourced_values(brand.design_system) | sourced_values(
                        brand.details, 'details'
                    )
                    for path, node in rows.items():
                        value = json.dumps(node['value'], ensure_ascii=False)[:100]
                        print(f'{path} [{node["source"]}, {node.get("ref")}]: {value}')
                    for image in brand.images:
                        print(f'image {image.id} {image.origin} {image.label}: {image.url}')
                    for source in brand.sources:
                        print(f'source {source.ref}: {source.status} {source.error or ""}')
                    print(turn.cost.model_dump_json())


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('brand')
    parser.add_argument('sources', nargs='*')
    parser.add_argument('--guideline', action='append', default=[])
    parser.add_argument('--message', default='')
    asyncio.run(main(parser.parse_args()))
