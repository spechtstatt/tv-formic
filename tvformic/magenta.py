"""Safe mapping helpers for Magenta TV Austria's public EPG and web player.

EPG channel numbers are deliberately kept separate from player channel
numbers. A public guide label is useful for discovery, but is not evidence
that the same number is accepted by the authenticated player URL.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import unicodedata
from typing import Iterable, Mapping
from urllib.parse import urlencode


PLAYER_BASE_URL = "https://tv.magenta.at/player/live"
_LABEL = re.compile(
    r"^\s*Kanalnummer\s*:\s*(?P<number>[0-9]+)\s*,\s*"
    r"Kanalname\s*:\s*(?P<name>.+?)\s*$",
    re.IGNORECASE,
)
_CHANNEL_ID = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_MAX_CHANNEL_NUMBER = 99999


@dataclass(frozen=True)
class GuideChannel:
    """A channel label discovered in the rendered public EPG."""

    number: int
    name: str


@dataclass(frozen=True)
class MagentaChannel:
    """Explicit player-number candidate for one app channel."""

    player_channel_number: int
    guide_name: str | None = None
    experimental: bool = False


from .providers import ProviderError, ProviderSource


class MagentaMappingError(ProviderError):
    """Base class for invalid or unresolved Magenta channel mappings."""


class InvalidGuideLabel(MagentaMappingError):
    """The supplied accessibility label does not match the observed format."""


class GuideChannelNotFound(MagentaMappingError):
    """No exact guide label matched the requested channel."""


class AmbiguousGuideChannel(MagentaMappingError):
    """More than one guide channel matched; an explicit override is needed."""


class UnmappedMagentaChannel(MagentaMappingError):
    """No manually verified player number is configured for this channel."""


def _positive_number(value: object, *, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise MagentaMappingError(f"{field} must be a positive integer")
    if not 1 <= value <= _MAX_CHANNEL_NUMBER:
        raise MagentaMappingError(
            f"{field} must be between 1 and {_MAX_CHANNEL_NUMBER}"
        )
    return value


def _normalize_name(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def parse_epg_accessible_label(label: str) -> GuideChannel:
    """Parse one observed EPG label such as ``Kanalnummer: 13, Kanalname: ATV HD``.

    This only reads rendered accessibility text. It does not fetch the EPG,
    sign in, inspect private endpoints, or claim that the number is playable.
    """
    if not isinstance(label, str):
        raise InvalidGuideLabel("EPG accessible label must be text")
    match = _LABEL.fullmatch(label)
    if not match:
        raise InvalidGuideLabel("EPG accessible label is not in the observed format")
    number = int(match.group("number"))
    try:
        _positive_number(number, field="guide channel number")
    except MagentaMappingError as exc:
        raise InvalidGuideLabel(str(exc)) from exc
    name = " ".join(match.group("name").split())
    if not name:
        raise InvalidGuideLabel("EPG accessible label has no channel name")
    return GuideChannel(number=number, name=name)


def parse_epg_accessible_labels(labels: Iterable[str]) -> tuple[GuideChannel, ...]:
    """Parse labels and reject conflicting duplicate guide numbers."""
    channels = tuple(parse_epg_accessible_label(label) for label in labels)
    seen: dict[int, str] = {}
    for channel in channels:
        prior = seen.get(channel.number)
        if prior is not None and _normalize_name(prior) != _normalize_name(channel.name):
            raise AmbiguousGuideChannel(
                f"guide number {channel.number} has conflicting rendered labels"
            )
        seen[channel.number] = channel.name
    return channels


def resolve_guide_channel(
    requested_name: str,
    channels: Iterable[GuideChannel],
    *,
    number_overrides: Mapping[str, int] | None = None,
) -> GuideChannel:
    """Resolve an exact displayed name, or a caller supplied number override.

    Names are compared after Unicode normalization, case folding, and
    whitespace collapse; there is no fuzzy or substring matching. An override
    is keyed by the exact requested name and takes precedence over name match.
    """
    if not isinstance(requested_name, str) or not requested_name.strip():
        raise GuideChannelNotFound("requested guide channel name is empty")
    channels = tuple(channels)
    overrides = number_overrides or {}
    if requested_name in overrides:
        number = _positive_number(
            overrides[requested_name], field="guide channel number override"
        )
        matches = [channel for channel in channels if channel.number == number]
        if not matches:
            raise GuideChannelNotFound(
                f"guide number override {number} is absent from the current EPG"
            )
        names = {_normalize_name(channel.name) for channel in matches}
        if len(names) != 1:
            raise AmbiguousGuideChannel(
                f"guide number override {number} has conflicting labels"
            )
        return matches[0]

    requested = _normalize_name(requested_name)
    matches = [
        channel for channel in channels
        if _normalize_name(channel.name) == requested
    ]
    if not matches:
        raise GuideChannelNotFound(
            f"no exact guide label found for {requested_name!r}"
        )
    if len(matches) != 1:
        raise AmbiguousGuideChannel(
            f"multiple guide labels match {requested_name!r}; configure a number override"
        )
    return matches[0]


def player_url(channel_number: int) -> str:
    """Build the official live-player URL for a manually verified number."""
    number = _positive_number(channel_number, field="player channel number")
    return f"{PLAYER_BASE_URL}?{urlencode({'channelNumber': number})}"


class MagentaProvider:
    """Resolve app channel IDs through explicit, verified player-number config.

    No channel numbers are bundled. Populate ``channels`` only after an
    eligible account has confirmed that a player's official URL plays the
    intended channel. EPG discovery is intentionally not an implicit fallback.
    """

    def __init__(self, channels: Mapping[str, MagentaChannel | Mapping[str, object]]):
        if not isinstance(channels, Mapping):
            raise MagentaMappingError("Magenta channels must be an object")
        validated: dict[str, MagentaChannel] = {}
        for channel_id, value in channels.items():
            if not isinstance(channel_id, str) or not _CHANNEL_ID.fullmatch(channel_id):
                raise MagentaMappingError(f"invalid channel ID: {channel_id!r}")
            if isinstance(value, MagentaChannel):
                entry = value
                if not isinstance(entry.experimental, bool):
                    raise MagentaMappingError(
                        f"experimental for {channel_id!r} must be a boolean"
                    )
                if entry.guide_name is not None and (
                    not isinstance(entry.guide_name, str) or not entry.guide_name.strip()
                ):
                    raise MagentaMappingError(
                        f"guide_name for {channel_id!r} must be non-empty text"
                    )
            elif isinstance(value, Mapping):
                if set(value) - {"player_channel_number", "guide_name", "experimental"}:
                    raise MagentaMappingError(
                        f"unknown mapping fields for {channel_id!r}"
                    )
                if "player_channel_number" not in value:
                    raise MagentaMappingError(
                        f"mapping for {channel_id!r} has no player_channel_number"
                    )
                guide_name = value.get("guide_name")
                experimental = value.get("experimental", False)
                if not isinstance(experimental, bool):
                    raise MagentaMappingError(
                        f"experimental for {channel_id!r} must be a boolean"
                    )
                if guide_name is not None and (
                    not isinstance(guide_name, str) or not guide_name.strip()
                ):
                    raise MagentaMappingError(
                        f"guide_name for {channel_id!r} must be non-empty text"
                    )
                entry = MagentaChannel(
                    player_channel_number=_positive_number(
                        value["player_channel_number"],
                        field=f"player_channel_number for {channel_id!r}",
                    ),
                    guide_name=guide_name.strip() if guide_name else None,
                    experimental=experimental,
                )
            else:
                raise MagentaMappingError(
                    f"mapping for {channel_id!r} must be an object"
                )
            _positive_number(
                entry.player_channel_number,
                field=f"player_channel_number for {channel_id!r}",
            )
            validated[channel_id] = entry
        self._channels = validated

    @classmethod
    def from_json(cls, path: str | Path) -> "MagentaProvider":
        """Load a provider-specific JSON file with a top-level ``channels`` map."""
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise MagentaMappingError(f"cannot read Magenta mapping JSON: {exc}") from exc
        if not isinstance(data, dict) or set(data) != {"channels"}:
            raise MagentaMappingError("Magenta JSON must contain only a channels object")
        if not isinstance(data["channels"], dict):
            raise MagentaMappingError("Magenta channels must be a JSON object")
        return cls(data["channels"])

    def resolve(self, channel_id: str) -> ProviderSource:
        """Resolve a configured app channel to the official web-player URL."""
        try:
            entry = self._channels[channel_id]
        except KeyError as exc:
            raise UnmappedMagentaChannel(
                f"Magenta channel {channel_id!r} has no configured player mapping"
            ) from exc
        return ProviderSource(
            url=player_url(entry.player_channel_number), browser_policy="magenta"
        )

    def login_url(self) -> str:
        """Return Magenta's official landing page for an explicit login action."""
        return 'https://tv.magenta.at/'
