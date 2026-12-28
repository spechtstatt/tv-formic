import json
import tempfile
import unittest
from pathlib import Path

from tvformic.config import AppConfig, Channel, load_config
from tvformic.i18n import translate


class ConfigTests(unittest.TestCase):
    def write_config(self, value):
        temp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False)
        json.dump(value, temp)
        temp.close()
        self.addCleanup(Path(temp.name).unlink, missing_ok=True)
        return temp.name

    def test_loads_starter_config_and_defaults_language(self):
        path = Path(__file__).parents[1] / "config" / "channels.json"
        config = load_config(path)
        self.assertIsInstance(config, AppConfig)
        self.assertEqual(config.language, "fr")
        self.assertEqual([c.id for c in config.channels], [
            "orf1", "orf2", "france24", "3sat", "magenta-atv", "magenta-orf1"
        ])
        self.assertEqual([c.source["engine"] for c in config.channels], [
            "browser", "browser", "mpv", "mpv", "browser", "browser"
        ])
        self.assertEqual([c.source.get("channel") for c in config.channels[:2]], ["orf1", "orf2"])
        self.assertEqual([c.number for c in config.channels[-2:]], [5, 6])
        self.assertEqual([c.source["provider"] for c in config.channels[-2:]], ["magenta", "magenta"])

    def test_named_provider_source_and_stable_channel_ids_are_validated(self):
        channel = {"id": "orf1", "name": "ORF 1",
                   "source": {"engine": "browser", "provider": "orf", "channel": "orf1"}}
        parsed = load_config(self.write_config({"channels": [channel]})).channels[0]
        self.assertEqual(parsed.source, channel["source"])
        for source in (
            {"engine": "browser", "provider": "orf"},
            {"engine": "browser", "channel": "orf1"},
            {"engine": "browser", "provider": "orf", "channel": "ORF 1"},
            {"engine": "browser", "provider": "orf", "channel": "orf1",
             "url": "https://on.orf.at/live?channel=orf1"},
        ):
            with self.subTest(source=source), self.assertRaises(ValueError):
                load_config(self.write_config({"channels": [dict(channel, source=source)]}))

    def test_missing_language_defaults_to_french(self):
        value = {"channels": [{"id": "one", "name": "One", "icon": None,
                              "source": {"engine": "browser", "url": "https://example.test/live"}}]}
        self.assertEqual(load_config(self.write_config(value)).language, "fr")

    def test_unsupported_language_warns_and_falls_back_to_french(self):
        value = {"language": "xx", "channels": [{"id": "one", "name": "One", "source": {"engine": "simulated"}}]}
        with self.assertWarnsRegex(RuntimeWarning, "using French"):
            self.assertEqual(load_config(self.write_config(value)).language, "fr")

    def test_icons_must_be_local_supported_paths(self):
        channel = {"id": "one", "name": "One", "source": {"engine": "simulated"}, "icon": "icons/one.png"}
        self.assertEqual(load_config(self.write_config({"channels": [channel]})).channels[0].icon, "icons/one.png")
        for icon in ("https://example.test/a.png", "icons/../../secret.png", "icons/a.svg"):
            channel["icon"] = icon
            with self.assertRaises(ValueError):
                load_config(self.write_config({"channels": [channel]}))

    def test_channel_thumbnail_and_symbol_use_same_safe_local_paths(self):
        channel = {"id": "one", "name": "One", "source": {"engine": "simulated"},
                   "thumbnail": "icons/one.jpg", "symbol": "icons/one-logo.png"}
        loaded = load_config(self.write_config({"channels": [channel]})).channels[0]
        self.assertEqual((loaded.thumbnail, loaded.symbol), ("icons/one.jpg", "icons/one-logo.png"))
        for field in ("thumbnail", "symbol"):
            invalid = dict(channel, **{field: "icons/../secret.png"})
            with self.assertRaises(ValueError):
                load_config(self.write_config({"channels": [invalid]}))

    def test_custom_card_style_and_label_are_validated(self):
        channel = {"id": "one", "name": "One", "source": {"engine": "simulated"},
                   "tile_style": "red", "tile_label": "One TV"}
        loaded = load_config(self.write_config({"channels": [channel]})).channels[0]
        self.assertEqual((loaded.tile_style, loaded.tile_label), ("red", "One TV"))
        for field, value in (("tile_style", "unknown"), ("tile_label", "x" * 41)):
            with self.assertRaises(ValueError):
                load_config(self.write_config({"channels": [dict(channel, **{field: value})]}))

    def test_card_title_and_subtitle_are_optional_and_validated(self):
        channel = {"id": "one", "name": "One", "source": {"engine": "simulated"},
                   "tile_title": "France 24", "tile_subtitle": "Français"}
        loaded = load_config(self.write_config({"channels": [channel]})).channels[0]
        self.assertEqual((loaded.tile_title, loaded.tile_subtitle), ("France 24", "Français"))
        for field in ("tile_title", "tile_subtitle"):
            for value in ("", "x" * 41, 5):
                with self.assertRaises(ValueError):
                    load_config(self.write_config({"channels": [dict(channel, **{field: value})]}))

    def test_channel_numbers_are_optional_unique_integers(self):
        channel = {"id": "one", "name": "One", "number": 12,
                   "source": {"engine": "simulated"}}
        loaded = load_config(self.write_config({"channels": [channel]})).channels[0]
        self.assertEqual(loaded.number, 12)
        for value in (0, 1000, True, "1", -1):
            with self.assertRaises(ValueError):
                load_config(self.write_config({"channels": [dict(channel, number=value)]}))
        with self.assertRaises(ValueError):
            load_config(self.write_config({"channels": [channel, dict(channel, id="two")]}))

    def test_rejects_duplicate_ids_and_credentialed_urls(self):
        ch = {"id": "same", "name": "One", "icon": None,
              "source": {"engine": "mpv", "url": "https://example.test/live"}}
        with self.assertRaises(ValueError):
            load_config(self.write_config({"channels": [ch, ch]}))
        ch["source"]["url"] = "https://user:secret@example.test/live"
        with self.assertRaises(ValueError):
            load_config(self.write_config({"channels": [ch]}))

    def test_rejects_unknown_engine_and_malformed_config(self):
        channel = {"id": "one", "name": "One", "icon": None,
                   "source": {"engine": "shell", "url": "https://example.test"}}
        with self.assertRaises(ValueError):
            load_config(self.write_config({"channels": [channel]}))
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory) / "malformed.json"
            temp.write_text("{", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_config(temp)

    def test_simulated_source_can_omit_url_and_only_accepts_unavailable_mode(self):
        channel = {"id": "one", "name": "One", "icon": None,
                   "source": {"engine": "simulated", "simulate": "unavailable"}}
        source = load_config(self.write_config({"channels": [channel]})).channels[0].source
        self.assertEqual(source, {"engine": "simulated", "simulate": "unavailable"})
        channel["source"]["simulate"] = "secret"
        with self.assertRaises(ValueError):
            load_config(self.write_config({"channels": [channel]}))

    def test_translation_falls_back_to_french_then_key(self):
        self.assertEqual(translate("playback.unavailable", "de"), "Nicht verfügbar")
        self.assertEqual(translate("connecting", "fr"), "Connexion à")
        self.assertEqual(translate("connecting", "de"), "Verbindung zu")
        self.assertEqual(translate("playback.unavailable", "xx"), "Indisponible")
        self.assertEqual(translate("missing.key", "de"), "missing.key")


if __name__ == "__main__":
    unittest.main()
