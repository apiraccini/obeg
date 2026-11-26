import re

HEX = re.compile(r'^#[0-9a-fA-F]{6}$')


def luminance(hex_colour: str) -> float:
    channels = [int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    light, dark = sorted((luminance(a), luminance(b)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def blend(a: str, b: str, amount: float) -> str:
    """`amount` of `b` mixed into `a`, as hex."""
    channels = (
        round(int(a[i : i + 2], 16) * (1 - amount) + int(b[i : i + 2], 16) * amount)
        for i in (1, 3, 5)
    )
    return '#' + ''.join(f'{c:02x}' for c in channels)


def most_readable(background: str, candidates: list[str]) -> str:
    return max(candidates, key=lambda c: contrast(c, background))
