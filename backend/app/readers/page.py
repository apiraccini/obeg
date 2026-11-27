import json
import re
from dataclasses import dataclass, field, replace
from typing import Any, Literal
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup, Tag

MAX_TEXT_CHARS = 20_000
MAX_FOOTER_CHARS = 3_000
MAX_IMAGE_CANDIDATES = 30
MAX_IMAGE_WIDTH = 1200  # px
MIN_IMAGE_SIZE = 32  # px; icons and tracking pixels are smaller
MAX_URL_CHARS = 2000
MAX_LINKS = 40

DROP_TAGS = ['script', 'style', 'noscript', 'template', 'svg', 'iframe', 'head', 'dialog']
BLOCK_TAGS = [
    'p', 'div', 'section', 'article', 'header', 'nav', 'main', 'aside', 'li', 'ul', 'ol',
    'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'table', 'tr', 'td', 'th', 'form', 'label',
    'blockquote', 'figure', 'figcaption', 'button', 'details', 'summary',
]  # fmt: skip
SOCIAL_HOSTS = (
    'instagram.com', 'facebook.com', 'tiktok.com', 'x.com', 'twitter.com', 'youtube.com',
    'pinterest.com', 'linkedin.com', 'threads.net',
)  # fmt: skip
NOT_PROFILE_PATHS = {'share', 'sharer', 'share.php', 'sharer.php', 'intent', 'watch', 'embed'}
IMAGE_VARIANT_PARAMS = {'width', 'height', 'w', 'h', 'v', 'crop', 'scale-down-to', 'q', 'quality'}
ORGANIZATION_TYPES = {'Organization', 'Corporation', 'OnlineStore', 'Store', 'LocalBusiness'}
BREAK = '\ue000'  # a private-use character: never in page text


@dataclass(frozen=True)
class Organization:
    """From the page's JSON-LD."""

    name: str | None = None
    logo_url: str | None = None
    address: str | None = None
    same_as: list[str] = field(default_factory=list)


type ImageHint = Literal['logo', 'og:image', 'body', 'header', 'footer']
# Header images that are not the logo are mostly mega-menu pictures.
HINT_ORDER: list[ImageHint] = ['logo', 'og:image', 'body', 'header', 'footer']


@dataclass(frozen=True)
class ImageCandidate:
    url: str
    alt: str
    hint: ImageHint
    width: int | None = None


@dataclass(frozen=True)
class ParsedPage:
    title: str | None
    description: str | None
    language: str | None
    site_name: str | None
    organization: Organization
    social_links: list[str]
    images: list[ImageCandidate]
    inline_css: list[str]
    stylesheet_urls: list[str]
    theme_color: str | None
    text: str
    """Visible text outside the footer; headings start with `# `, buttons look like `[Shop now]`."""
    footer_text: str
    """Kept apart so it survives truncation."""
    links: list[tuple[str, str]] = field(default_factory=list)
    """Same-site menu and footer links, as (text, URL)."""


def parse_page(html: str, base_url: str) -> ParsedPage:
    soup = BeautifulSoup(html, 'html.parser')
    organization = find_organization(soup, base_url)
    title = soup.title.get_text(strip=True) if soup.title else ''
    description = meta_content(soup, 'description') or meta_content(soup, 'og:description')
    site_name = meta_content(soup, 'og:site_name')
    theme_color = meta_content(soup, 'theme-color')
    html_tag = soup.find('html')
    language = str(html_tag.get('lang') or '').strip() if isinstance(html_tag, Tag) else ''
    social_links = find_social_links(soup, base_url, organization.same_as)
    links = find_site_links(soup, base_url)
    images = find_images(soup, base_url, organization.logo_url)
    inline_css = [tag.get_text() for tag in soup.find_all('style')]
    inline_css += [str(tag['style']) for tag in soup.find_all(style=True)]
    stylesheet_urls = [
        url
        for link in soup.find_all('link', href=True)
        if 'stylesheet' in link.get_attribute_list('rel')
        and (url := absolute(base_url, str(link['href'])))
    ]

    for tag in soup.find_all(DROP_TAGS):
        tag.decompose()
    for tag in soup.find_all(is_hidden):
        tag.decompose()
    footers = [footer.extract() for footer in soup.find_all('footer')]

    return ParsedPage(
        title=title or None,
        description=description,
        language=language or None,
        site_name=site_name,
        organization=organization,
        social_links=social_links,
        images=images,
        inline_css=inline_css,
        stylesheet_urls=stylesheet_urls,
        theme_color=theme_color,
        text=visible_text(soup)[:MAX_TEXT_CHARS],
        footer_text='\n'.join(visible_text(footer) for footer in footers)[:MAX_FOOTER_CHARS],
        links=links,
    )


def absolute(base_url: str, href: str) -> str | None:
    """`href` resolved against the page; None when it is not a valid URL."""
    try:
        return urljoin(base_url, href.strip())
    except ValueError:
        return None


def meta_content(soup: BeautifulSoup, key: str) -> str | None:
    tag = soup.find('meta', attrs={'name': key}) or soup.find('meta', attrs={'property': key})
    if not isinstance(tag, Tag) or not tag.get('content'):
        return None
    return str(tag['content']).strip() or None


def is_hidden(tag: Tag) -> bool:
    style = str(tag.get('style', '')).replace(' ', '').lower()
    return (
        tag.has_attr('hidden')
        or tag.get('aria-hidden') == 'true'
        or 'display:none' in style
        or 'visibility:hidden' in style
    )


def is_button(tag: Tag) -> bool:
    classes = ' '.join(tag.get_attribute_list('class')).lower()
    return tag.name == 'button' or (tag.name == 'a' and ('button' in classes or 'btn' in classes))


def visible_text(root: Tag) -> str:
    """Text in reading order, one block per line, repeated lines dropped (menus, carousels)."""
    root = BeautifulSoup(str(root), 'html.parser')
    for br in root.find_all('br'):
        br.replace_with(BREAK)
    for heading in root.find_all(['h1', 'h2', 'h3']):
        heading.insert(0, '# ')
    for button in root.find_all(is_button):
        button.insert(0, '[')
        button.append(']')
    for block in root.find_all([*BLOCK_TAGS, 'a']):
        if block.name != 'a' or is_button(block):
            block.insert_before(BREAK)
            block.insert_after(BREAK)

    lines: list[str] = []
    seen: set[str] = set()
    for raw in root.get_text().split(BREAK):
        line = re.sub(r'\s+', ' ', raw).strip()
        line = re.sub(r'\[ | \]', lambda m: m.group().strip(), line)
        if not re.search(r'\w', line) or line in seen:
            continue
        seen.add(line)
        lines.append(line)
    return '\n'.join(lines)


def json_ld_nodes(soup: BeautifulSoup) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    for script in soup.find_all('script', attrs={'type': 'application/ld+json'}):
        try:
            data = json.loads(script.get_text())
        except ValueError:
            continue
        stack = [data]
        while stack:
            item = stack.pop()
            if isinstance(item, list):
                stack.extend(item)
            elif isinstance(item, dict):
                nodes.append(item)
                stack.extend(item.get('@graph', []))
    return nodes


def find_organization(soup: BeautifulSoup, base_url: str) -> Organization:
    for node in json_ld_nodes(soup):
        types = node.get('@type', [])
        types = {types} if isinstance(types, str) else set(types)
        if not types & ORGANIZATION_TYPES:
            continue
        logo = node.get('logo')
        logo = logo.get('url') if isinstance(logo, dict) else logo
        same_as = node.get('sameAs', [])
        same_as = [same_as] if isinstance(same_as, str) else same_as
        return Organization(
            name=node.get('name') if isinstance(node.get('name'), str) else None,
            logo_url=absolute(base_url, logo) if isinstance(logo, str) else None,
            address=format_address(node.get('address')),
            same_as=[url for url in same_as if isinstance(url, str)],
        )
    return Organization()


def format_address(address: Any) -> str | None:
    if isinstance(address, str):
        return address.strip() or None
    if not isinstance(address, dict):
        return None
    country = address.get('addressCountry')
    country = country.get('name') if isinstance(country, dict) else country
    keys = ['streetAddress', 'postalCode', 'addressLocality', 'addressRegion']
    parts = [address.get(key) for key in keys] + [country]
    return ', '.join(str(part).strip() for part in parts if part) or None


def find_social_links(soup: BeautifulSoup, base_url: str, same_as: list[str]) -> list[str]:
    """Brand profiles, not share buttons."""
    hrefs = [str(a['href']) for a in soup.find_all('a', href=True)] + same_as
    links: list[str] = []
    for href in hrefs:
        if (url := absolute(base_url, href)) is None:
            continue
        parts = urlsplit(url)
        host = parts.netloc.lower().removeprefix('www.')
        if not any(host == social or host.endswith(f'.{social}') for social in SOCIAL_HOSTS):
            continue
        first_segment = parts.path.strip('/').split('/')[0].lower()
        if not first_segment or first_segment in NOT_PROFILE_PATHS:
            continue
        link = urlunsplit(('https', host, parts.path.rstrip('/'), '', ''))
        if link not in links:
            links.append(link)
    return links


def site_host(url: str) -> str:
    return urlsplit(url).netloc.lower().removeprefix('www.')


def find_site_links(soup: BeautifulSoup, base_url: str) -> list[tuple[str, str]]:
    """Links in the header, menus and footer to other pages of this site."""
    host = site_host(base_url)
    links: dict[str, str] = {}
    for a in soup.select('header a[href], nav a[href], footer a[href]'):
        url = absolute(base_url, str(a['href']))
        text = re.sub(r'\s+', ' ', a.get_text(' ', strip=True))
        if url is None or not text or site_host(url) != host:
            continue
        parts = urlsplit(url)
        if parts.scheme not in ('http', 'https'):
            continue
        url = urlunsplit(parts._replace(fragment=''))
        if url.rstrip('/') != base_url.split('#')[0].rstrip('/'):
            links.setdefault(url, text[:60])
    return [(text, url) for url, text in list(links.items())[:MAX_LINKS]]


def find_images(soup: BeautifulSoup, base_url: str, logo_url: str | None) -> list[ImageCandidate]:
    """Sendable raster images, logo first, one per file whatever its size variants."""
    found: list[ImageCandidate] = []
    if logo_url:
        found.append(ImageCandidate(url=logo_url, alt='', hint='logo'))
    og_image = meta_content(soup, 'og:image')
    if og_image and (url := absolute(base_url, og_image)):
        found.append(ImageCandidate(url=url, alt='', hint='og:image'))
    for img in soup.find_all('img'):
        src, width = pick_source(img)
        if not src or (url := absolute(base_url, src)) is None:
            continue
        declared = [int_or_none(img.get(key)) for key in ('width', 'height')]
        if any(size is not None and size < MIN_IMAGE_SIZE for size in declared):
            continue
        alt = str(img.get('alt', '')).strip()
        found.append(
            ImageCandidate(url=url, alt=alt, hint=image_hint(img, url, base_url), width=width)
        )

    images: list[ImageCandidate] = []
    seen: set[str] = set()
    for image in sorted(found, key=lambda image: HINT_ORDER.index(image.hint)):
        parts = urlsplit(image.url)
        if parts.scheme not in ('http', 'https') or len(image.url) > MAX_URL_CHARS:
            continue
        if parts.path.lower().endswith('.svg'):
            continue  # most email clients don't show SVG
        query = [(k, v) for k, v in parse_qsl(parts.query) if k not in IMAGE_VARIANT_PARAMS]
        key = f'{parts.netloc}{parts.path}?{urlencode(query)}'
        if key not in seen:
            seen.add(key)
            # Email clients block http images, like Shopify's og:image.
            images.append(replace(image, url=urlunsplit(parts._replace(scheme='https'))))
    return images[:MAX_IMAGE_CANDIDATES]


def pick_source(img: Tag) -> tuple[str | None, int | None]:
    """The largest `srcset` entry up to MAX_IMAGE_WIDTH, else `src`."""
    srcset = str(img.get('srcset') or img.get('data-srcset') or '')
    entries: list[tuple[int, str]] = []
    for entry in re.split(r'(?<=\d[wx])\s*,\s*', srcset.strip()):
        url, _, descriptor = entry.strip().partition(' ')
        width = int_or_none(descriptor.strip().removesuffix('w'))
        if url and width:
            entries.append((width, url))
    if entries:
        fitting = [entry for entry in entries if entry[0] <= MAX_IMAGE_WIDTH]
        width, url = max(fitting) if fitting else min(entries)
        return url, width
    src = img.get('src') or img.get('data-src')
    return (str(src).strip() or None if src else None), int_or_none(img.get('width'))


def image_hint(img: Tag, url: str, base_url: str) -> ImageHint:
    """A header image is the logo if it links home (the root or this page) or says "logo"."""
    if img.find_parent(['header', 'nav']) is not None:
        link = img.find_parent('a')
        home_paths = {'/', urlsplit(base_url).path or '/'}
        raw_href = str(link.get('href', '')).strip() if link else ''
        href = absolute(base_url, raw_href) if raw_href and raw_href[0] != '#' else None
        home_link = href is not None and (urlsplit(href).path or '/') in home_paths
        words = ' '.join([str(img.get('alt', '')), str(img.get('class', '')), urlsplit(url).path])
        # Not inside a word: Italian "catalogo" is no logo.
        is_logo = home_link or re.search(r'(?<![a-z])logo', words.lower())
        return 'logo' if is_logo else 'header'
    return 'footer' if img.find_parent('footer') is not None else 'body'


def int_or_none(value: object) -> int | None:
    try:
        return int(str(value))
    except ValueError:
        return None
