import unittest

from tvformic.providers import (ProviderRegistry, ProviderSource,
                                UnknownChannelError, UnknownProviderError)


class NamedProvider:
    def resolve(self, channel_id):
        if channel_id == "news-one":
            return ProviderSource("https://stream.example/news.m3u8")
        raise UnknownChannelError("no matching channel")


class ProviderRegistryTests(unittest.TestCase):
    def test_named_channel_resolves_without_dashboard_url(self):
        registry = ProviderRegistry({"example": NamedProvider()})
        source = registry.resolve({"engine": "browser", "provider": "example",
                                   "channel": "news-one"})
        self.assertEqual(source["url"], "https://stream.example/news.m3u8")
        self.assertNotIn("browser_policy", source)

    def test_orf_named_channel_uses_stable_id_and_browser_policy(self):
        source = ProviderRegistry().resolve({"engine": "browser", "provider": "orf",
                                             "channel": "orf1"})
        self.assertEqual(source["url"], "https://on.orf.at/live?channel=orf1")
        self.assertEqual(source["browser_policy"], "orf")

    def test_legacy_orf_host_recognition_is_confined_to_resolver(self):
        original = {"engine": "browser", "url": "https://sub.orf.at/live?channel=orf2"}
        resolved = ProviderRegistry().resolve(original)
        self.assertEqual(resolved["browser_policy"], "orf")
        self.assertNotIn("provider", original)
        self.assertNotIn("browser_policy", original)
        self.assertNotIn("browser_policy", ProviderRegistry().resolve(
            {"engine": "browser", "url": "https://example.test/live"}))

    def test_unknown_provider_and_unknown_or_ambiguous_channel_fail_closed(self):
        registry = ProviderRegistry({"example": NamedProvider()})
        with self.assertRaises(UnknownProviderError):
            registry.resolve({"engine": "browser", "provider": "missing", "channel": "news-one"})
        with self.assertRaises(UnknownChannelError):
            registry.resolve({"engine": "browser", "provider": "example", "channel": "ambiguous"})

    def test_invalid_provider_url_is_rejected(self):
        registry = ProviderRegistry({"example": type("BadProvider", (), {
            "resolve": lambda _self, _channel: ProviderSource("javascript:alert(1)")
        })()})
        with self.assertRaises(ValueError):
            registry.resolve({"engine": "browser", "provider": "example", "channel": "news-one"})


if __name__ == "__main__":
    unittest.main()
