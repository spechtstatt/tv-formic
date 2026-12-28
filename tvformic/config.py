"""Configuration loading for tv-formic."""

from dataclasses import dataclass
import json
import os
import re
import sys
import warnings
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Channel:
    id: str
    name: str
    icon: str | None
    source: dict[str, str]
    thumbnail: str | None = None
    symbol: str | None = None
    tile_style: str = 'slate'
    tile_label: str | None = None
    tile_title: str | None = None
    tile_subtitle: str | None = None
    number: int | None = None


@dataclass(frozen=True)
class AppConfig:
    language: str
    channels: list[Channel]


def default_config_path() -> Path:
    configured = os.environ.get('TVFORMIC_CONFIG')
    if configured:
        return Path(configured)
    installed = Path('/etc/tv-formic/channels.json')
    if installed.is_file():
        return installed
    source_tree = Path(__file__).resolve().parent.parent / 'config/channels.json'
    if source_tree.is_file():
        return source_tree
    return Path(sys.prefix) / 'share/tv-formic/config/channels.json'


def _nonempty_string(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    if value != value.strip():
        raise ValueError(f"{field} must not have surrounding whitespace")
    return value


def _parse_channel(value: Any, index: int) -> Channel:
    prefix = f"channels[{index}]"
    if not isinstance(value, dict):
        raise ValueError(f"{prefix} must be an object")
    channel_id = _nonempty_string(value.get("id"), f"{prefix}.id")
    name = _nonempty_string(value.get("name"), f"{prefix}.name")
    number = value.get('number')
    if number is not None and (isinstance(number, bool) or not isinstance(number, int) or not 1 <= number <= 999):
        raise ValueError(f'{prefix}.number must be an integer from 1 to 999')
    images = {}
    for field in ("icon", "thumbnail", "symbol"):
        path = value.get(field)
        if path is not None and (not isinstance(path, str) or not re.fullmatch(
                r"icons/[A-Za-z0-9][A-Za-z0-9._-]{0,127}\.(?:png|jpe?g|webp)", path, re.IGNORECASE)):
            raise ValueError(f"{prefix}.{field} must be null or a local icons/ PNG, JPEG or WebP path")
        images[field] = path

    tile_style = value.get('tile_style', 'slate')
    if tile_style not in ('slate', 'red', 'blue', 'dark'):
        raise ValueError(f'{prefix}.tile_style must be slate, red, blue or dark')
    text_fields = {}
    for field in ('tile_label', 'tile_title', 'tile_subtitle'):
        text = value.get(field)
        if text is not None:
            text = _nonempty_string(text, f'{prefix}.{field}')
            if len(text) > 40:
                raise ValueError(f'{prefix}.{field} must be at most 40 characters')
        text_fields[field] = text

    source = value.get("source")
    allowed_source_fields = {"engine", "url", "simulate", "provider", "channel"}
    if not isinstance(source, dict) or not {"engine"} <= set(source) or not set(source) <= allowed_source_fields:
        raise ValueError(f"{prefix}.source must contain engine and only engine, url, simulate, provider, and channel")
    engine = _nonempty_string(source.get("engine"), f"{prefix}.source.engine")
    if engine not in {"browser", "mpv", "simulated"}:
        raise ValueError(f"{prefix}.source.engine must be browser, mpv, or simulated")
    parsed_source = {"engine": engine}
    has_provider = "provider" in source or "channel" in source
    if has_provider:
        provider = _nonempty_string(source.get("provider"), f"{prefix}.source.provider")
        channel = _nonempty_string(source.get("channel"), f"{prefix}.source.channel")
        if not re.fullmatch(r"[a-z][a-z0-9]*(?:[-_][a-z0-9]+)*", channel):
            raise ValueError(f"{prefix}.source.channel must be a stable lowercase channel ID")
        if "url" in source:
            raise ValueError(f"{prefix}.source must use either a provider/channel or a direct URL")
        if engine == "simulated":
            raise ValueError(f"{prefix}.source.provider is only valid for browser or mpv engines")
        parsed_source.update({"provider": provider, "channel": channel})
    if "url" in source:
        url = _nonempty_string(source.get("url"), f"{prefix}.source.url")
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.netloc or parts.username or parts.password:
            raise ValueError(f"{prefix}.source.url must be an HTTP(S) URL without credentials")
        parsed_source["url"] = url
    elif engine != "simulated" and not has_provider:
        raise ValueError(f"{prefix}.source.url is required unless engine is simulated")
    if "simulate" in source:
        simulate = _nonempty_string(source.get("simulate"), f"{prefix}.source.simulate")
        if simulate != "unavailable":
            raise ValueError(f"{prefix}.source.simulate must be unavailable")
        if engine != "simulated":
            raise ValueError(f"{prefix}.source.simulate is only valid for simulated engine")
        parsed_source["simulate"] = simulate
    return Channel(channel_id, name, images['icon'], parsed_source,
                   images['thumbnail'], images['symbol'], tile_style,
                   text_fields['tile_label'], text_fields['tile_title'], text_fields['tile_subtitle'], number)


def load_config(path: str | Path) -> AppConfig:
    """Load a JSON config, defaulting the interface language to French."""
    try:
        with Path(path).open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid configuration JSON: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise ValueError("configuration must be a JSON object")

    language = data.get("language", "fr")
    if not isinstance(language, str) or not language.strip():
        raise ValueError("language must be a non-empty string")
    language = language.lower()
    if language not in {"fr", "de"}:
        warnings.warn(f"Unsupported language {language!r}; using French", RuntimeWarning)
        language = "fr"

    raw_channels = data.get("channels")
    if not isinstance(raw_channels, list) or not raw_channels:
        raise ValueError("channels must be a non-empty list")
    channels = [_parse_channel(item, i) for i, item in enumerate(raw_channels)]
    ids = [channel.id for channel in channels]
    if len(ids) != len(set(ids)):
        raise ValueError("channel ids must be unique")
    numbers = [channel.number for channel in channels if channel.number is not None]
    if len(numbers) != len(set(numbers)):
        raise ValueError('channel numbers must be unique')
    return AppConfig(language, channels)
