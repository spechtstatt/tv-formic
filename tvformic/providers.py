"""Provider source resolution, separate from playback engine selection.

Providers own channel lookup and provider-specific browser interaction policy.
Engines own the mechanics of launching MPV, Firefox, or a simulator.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit


class ProviderError(ValueError):
    """Base class for a source that a provider cannot resolve."""


class UnknownProviderError(ProviderError):
    pass


class UnknownChannelError(ProviderError):
    pass


@dataclass(frozen=True)
class ProviderSource:
    url: str
    browser_policy: str | None = None


class Provider(Protocol):
    def resolve(self, channel_id: str) -> ProviderSource: ...


class ORFProvider:
    """ORF's stable channel IDs and current public live page URLs."""

    _CHANNELS = {
        "orf1": "https://on.orf.at/live?channel=orf1",
        "orf2": "https://on.orf.at/live?channel=orf2",
    }

    def resolve(self, channel_id: str) -> ProviderSource:
        try:
            url = self._CHANNELS[channel_id]
        except KeyError as exc:
            raise UnknownChannelError(f"ORF has no configured source for channel {channel_id!r}") from exc
        return ProviderSource(url=url, browser_policy="orf")


class ProviderRegistry:
    """Small injectable provider registry; no dynamic plugin loading."""

    def __init__(self, providers: dict[str, Provider] | None = None, *,
                 recognize_legacy_orf_urls: bool = True):
        self._providers: dict[str, Provider] = {}
        self.recognize_legacy_orf_urls = recognize_legacy_orf_urls
        self.register("orf", ORFProvider())
        for name, provider in (providers or {}).items():
            self.register(name, provider)

    def register(self, name: str, provider: Provider) -> None:
        if not isinstance(name, str) or not name or name.strip() != name:
            raise ValueError("provider name must be a non-empty string")
        if not callable(getattr(provider, "resolve", None)):
            raise TypeError("provider must implement resolve(channel_id)")
        self._providers[name] = provider

    def login_url(self, provider_name: str) -> str:
        """Return a provider-owned HTTPS login URL, if explicitly supported."""
        provider = self._providers.get(provider_name)
        operation = getattr(provider, 'login_url', None)
        if not callable(operation):
            raise UnknownProviderError(f"provider {provider_name!r} has no supported login flow")
        url = operation()
        parts = urlsplit(url) if isinstance(url, str) else None
        if (parts is None or parts.scheme != 'https' or not parts.netloc or
                parts.username or parts.password):
            raise ProviderError('provider login URL must be an HTTPS URL without credentials')
        return url

    def resolve(self, source: dict, *, fallback_url_provider: bool = True) -> dict:
        """Return a new playback source with a resolved URL and policy key.

        Older configurations containing a direct ORF URL are recognized here,
        at the provider boundary, and keep their original URL.
        """
        if not isinstance(source, dict):
            raise ProviderError("source must be an object")
        result = dict(source)
        provider_name = result.get("provider")
        channel_id = result.get("channel")
        if provider_name is None and fallback_url_provider and self.recognize_legacy_orf_urls:
            host = (urlsplit(result.get("url", "")).hostname or "").lower()
            if host == "orf.at" or host.endswith(".orf.at"):
                result["provider"] = "orf"
                result["browser_policy"] = "orf"
            return result
        if provider_name is None:
            return result
        provider = self._providers.get(provider_name)
        if provider is None:
            raise UnknownProviderError(f"unknown provider {provider_name!r}")
        if not isinstance(channel_id, str) or not channel_id:
            raise UnknownChannelError(f"provider {provider_name!r} requires a channel ID")
        resolved = provider.resolve(channel_id)
        if not isinstance(resolved, ProviderSource):
            raise ProviderError(f"provider {provider_name!r} returned an invalid source")
        parts = urlsplit(resolved.url)
        if parts.scheme not in {"http", "https"} or not parts.netloc or parts.username or parts.password:
            raise ProviderError(f"provider {provider_name!r} returned an invalid URL")
        result["url"] = resolved.url
        if resolved.browser_policy:
            result["browser_policy"] = resolved.browser_policy
        return result


def default_provider_registry(*, magenta_mapping_path=None) -> ProviderRegistry:
    """Return standard providers; Magenta is inert until explicit mappings exist."""
    from .magenta import MagentaProvider

    magenta = (MagentaProvider.from_json(magenta_mapping_path)
               if magenta_mapping_path is not None else MagentaProvider({}))
    return ProviderRegistry({"magenta": magenta})
