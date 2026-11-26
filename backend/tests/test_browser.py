"""Chrome is replaced by small shell scripts, except in the test marked `real_chrome`."""

import asyncio
import re
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from app.config import Settings
from app.readers import browser
from app.readers.base import ReadError
from app.readers.browser import chrome_path, render_page
from tests.helpers import real_chrome

pytestmark = pytest.mark.anyio

type FakeChrome = Callable[[str], None]


@pytest.fixture
def fake_chrome(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, settings: Settings) -> FakeChrome:
    def install(script: str) -> None:
        path = tmp_path / 'chrome'
        path.write_text(f'#!/bin/sh\n{script}\n')
        path.chmod(0o755)
        monkeypatch.setattr(settings, 'chrome_path', path)

    return install


def exits(pid: int) -> bool:
    """Whether the process is gone or a zombie within two seconds."""
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        try:
            if Path(f'/proc/{pid}/stat').read_text().split()[2] == 'Z':
                return True
        except OSError:
            return True
        time.sleep(0.01)
    return False


async def wait_for_file(path: Path) -> str:
    while not path.exists() or not path.read_text().strip():
        await asyncio.sleep(0.01)
    return path.read_text().strip()


def test_chrome_path_is_the_configured_one_else_the_newest_installed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    monkeypatch.setattr(settings, 'chrome_path', None)
    monkeypatch.setattr(settings, 'chrome_dir', tmp_path)
    with pytest.raises(ReadError, match='Chrome is not installed'):
        chrome_path()
    for version in ['158.0.1', '159.0.2']:
        binary = tmp_path / version / 'chrome-headless-shell-linux64' / 'chrome-headless-shell'
        binary.parent.mkdir(parents=True)
        binary.touch()
    assert chrome_path().parts[-3] == '159.0.2'
    monkeypatch.setattr(settings, 'chrome_path', Path('/opt/chrome'))
    assert chrome_path() == Path('/opt/chrome')


@pytest.mark.parametrize('no_sandbox', [True, False])
async def test_a_loaded_page_gives_the_screenshot_and_dom(
    fake_chrome: FakeChrome,
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    tmp_path: Path,
    no_sandbox: bool,
) -> None:
    args = tmp_path / 'args'
    fake_chrome(
        f'echo "$@" > {args}\n'
        'for arg in "$@"; do case "$arg" in --screenshot=*) printf PNG > "${arg#*=}";; esac; done\n'
        'echo "<p>Built by JS</p>"'
    )
    monkeypatch.setattr(settings, 'chrome_no_sandbox', no_sandbox)
    rendered = await render_page('https://acme.test/', window=(800, 600))
    assert (rendered.screenshot, rendered.html.strip()) == (b'PNG', '<p>Built by JS</p>')
    given = args.read_text().split()
    assert '--window-size=800,600' in given and given[-1] == 'https://acme.test/'
    assert ('--no-sandbox' in given) is no_sandbox


async def test_a_huge_dom_is_cut_at_the_cap(
    fake_chrome: FakeChrome, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_chrome(
        'for arg in "$@"; do case "$arg" in --screenshot=*) printf PNG > "${arg#*=}";; esac; done\n'
        'echo "<p>0123456789</p>"'
    )
    monkeypatch.setattr(browser, 'MAX_DOM_BYTES', 5)
    assert (await render_page('https://acme.test/')).html == '<p>01'


@pytest.mark.parametrize(
    ('script', 'reason'),
    [
        ('echo "Page load failed: net::ERR_FAILED" >&2; exit 1', 'net::ERR_FAILED'),
        ('exit 0', 'Chrome exited with 0'),
    ],
    ids=['load failed', 'no screenshot'],
)
async def test_a_failed_load_says_why(fake_chrome: FakeChrome, script: str, reason: str) -> None:
    fake_chrome(script)
    with pytest.raises(ReadError, match=re.escape(f'could not load the website ({reason}).')):
        await render_page('https://acme.test/')


async def test_a_chrome_that_cannot_start_is_a_read_error(
    monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    monkeypatch.setattr(settings, 'chrome_path', Path('/nonexistent/chrome'))
    with pytest.raises(ReadError, match='could not start'):
        await render_page('https://acme.test/')


async def test_a_page_that_never_loads_is_killed_at_the_timeout(
    fake_chrome: FakeChrome, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    pid_file = tmp_path / 'pid'
    fake_chrome(f'sleep 30 & echo $! > {pid_file}; wait')
    monkeypatch.setattr(settings, 'chrome_timeout_seconds', 0.5)
    start = time.monotonic()
    with pytest.raises(ReadError, match=re.escape('did not load within 0.5 s')):
        await render_page('https://slow.test/')
    assert time.monotonic() - start < 5
    assert exits(int(pid_file.read_text()))


async def test_a_cancelled_render_kills_chrome(fake_chrome: FakeChrome, tmp_path: Path) -> None:
    pid_file = tmp_path / 'pid'
    fake_chrome(f'sleep 30 & echo $! > {pid_file}; wait')
    task = asyncio.create_task(render_page('https://slow.test/'))
    pid = int(await asyncio.wait_for(wait_for_file(pid_file), 5))
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert exits(pid)


@real_chrome
async def test_real_chrome_renders_the_window_and_the_dom_after_scripts(
    tmp_path: Path, settings: Settings
) -> None:
    page = tmp_path / 'page.html'
    page.write_text(
        '<html><body><div id="app"></div>'
        '<script>document.getElementById("app").textContent = "Built by JS";</script>'
        '</body></html>'
    )
    rendered = await render_page(page.as_uri())
    width, height = (int.from_bytes(rendered.screenshot[i : i + 4]) for i in (16, 20))
    assert (width, height) == settings.website_window
    assert '<div id="app">Built by JS</div>' in rendered.html
