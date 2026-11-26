import asyncio
import contextlib
import os
import re
import signal
import tempfile
from dataclasses import dataclass
from pathlib import Path

from app.config import get_settings
from app.readers.base import USER_AGENT, ReadError

MAX_DOM_BYTES = 5_000_000


@dataclass(frozen=True)
class RenderedPage:
    screenshot: bytes
    html: str
    """The DOM after scripts ran."""


def chrome_path() -> Path:
    settings = get_settings()
    if settings.chrome_path:
        return settings.chrome_path
    installed = sorted(settings.chrome_dir.glob('*/chrome-headless-shell-*/chrome-headless-shell'))
    if not installed:
        raise ReadError('Chrome is not installed; run `just setup`.')
    return installed[-1]


async def render_page(url: str, window: tuple[int, int] | None = None) -> RenderedPage:
    """Capture at the load event; no `--virtual-time-budget`, which hangs on animated pages."""
    settings = get_settings()
    window = window or settings.website_window
    timeout = settings.chrome_timeout_seconds
    with tempfile.TemporaryDirectory(prefix='obeg-chrome-') as tmp:
        shot = Path(tmp) / 'shot.png'
        args = [
            f'--user-data-dir={tmp}/profile',
            f'--user-agent={USER_AGENT}',
            f'--window-size={window[0]},{window[1]}',
            '--hide-scrollbars',
            '--disable-dev-shm-usage',
            f'--screenshot={shot}',
            '--dump-dom',
        ]
        if os.geteuid() == 0 or settings.chrome_no_sandbox:
            args.append('--no-sandbox')
        try:
            process = await asyncio.create_subprocess_exec(
                chrome_path(),
                *args,
                url,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                start_new_session=True,
            )
        except OSError as e:
            raise ReadError(f'The browser could not start ({type(e).__name__}).') from e
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout)
        except BaseException as e:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            await asyncio.shield(process.wait())
            if isinstance(e, TimeoutError):
                raise ReadError(f'The website did not load within {timeout:g} s.') from e
            raise

        if process.returncode != 0 or not shot.exists():
            error = re.search(r'Page load failed: (\S+)', stderr.decode(errors='replace'))
            reason = error.group(1) if error else f'Chrome exited with {process.returncode}'
            raise ReadError(f'The browser could not load the website ({reason}).')
        return RenderedPage(
            screenshot=shot.read_bytes(), html=stdout[:MAX_DOM_BYTES].decode(errors='replace')
        )
