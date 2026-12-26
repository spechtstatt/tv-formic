import json
from pathlib import Path
import tempfile
import unittest

from tvformic.magenta import (
    AmbiguousGuideChannel,
    GuideChannel,
    GuideChannelNotFound,
    InvalidGuideLabel,
    MagentaMappingError,
    MagentaProvider,
    UnmappedMagentaChannel,
    parse_epg_accessible_label,
    parse_epg_accessible_labels,
    player_url,
    resolve_guide_channel,
)
from tvformic.browser_policies import MagentaBrowserPolicy
from tvformic.playback import PlaybackStatus
from tvformic.providers import default_provider_registry


FIXTURES = Path(__file__).parent / "fixtures"


class MagentaMappingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        labels = json.loads(
            (FIXTURES / "magenta-epg-accessible-labels.json").read_text(
                encoding="utf-8"
            )
        )
        cls.observed_guide_channels = parse_epg_accessible_labels(labels)

    def test_parse_observed_accessible_label(self):
        self.assertEqual(
            parse_epg_accessible_label("Kanalnummer: 13, Kanalname: ATV HD"),
            GuideChannel(number=13, name="ATV HD"),
        )

    def test_rejects_non_observed_or_invalid_labels(self):
        for label in (
            "Kanal 13 ATV HD",
            "Kanalnummer: 0, Kanalname: ATV HD",
            "Kanalnummer: 13, Kanalname:   ",
        ):
            with self.subTest(label=label), self.assertRaises(InvalidGuideLabel):
                parse_epg_accessible_label(label)

    def test_exact_name_resolution_is_normalized_but_not_fuzzy(self):
        self.assertEqual(
            resolve_guide_channel("  orf   1 hd ", self.observed_guide_channels),
            GuideChannel(number=11, name="ORF 1 HD"),
        )
        with self.assertRaises(GuideChannelNotFound):
            resolve_guide_channel("ORF 1", self.observed_guide_channels)

    def test_explicit_guide_number_override(self):
        self.assertEqual(
            resolve_guide_channel(
                "Austria 1", self.observed_guide_channels,
                number_overrides={"Austria 1": 12},
            ),
            GuideChannel(number=12, name="ORF 2 Wien HD"),
        )
        with self.assertRaises(GuideChannelNotFound):
            resolve_guide_channel(
                "Austria 1", self.observed_guide_channels,
                number_overrides={"Austria 1": 99},
            )

    def test_duplicate_exact_name_requires_explicit_override(self):
        channels = (GuideChannel(11, "ORF 2 HD"), GuideChannel(12, "ORF 2 HD"))
        with self.assertRaises(AmbiguousGuideChannel):
            resolve_guide_channel("ORF 2 HD", channels)
        self.assertEqual(
            resolve_guide_channel(
                "ORF 2 HD", channels, number_overrides={"ORF 2 HD": 12}
            ),
            GuideChannel(12, "ORF 2 HD"),
        )

    def test_conflicting_duplicate_guide_number_is_rejected(self):
        with self.assertRaises(AmbiguousGuideChannel):
            parse_epg_accessible_labels([
                "Kanalnummer: 11, Kanalname: ORF 1 HD",
                "Kanalnummer: 11, Kanalname: ATV HD",
            ])

    def test_url_construction_uses_fixed_official_host_and_valid_number(self):
        # 13 is only the example player URL number from issue #27; this assertion
        # tests URL construction and is not a claim that the public EPG mapping
        # has been verified for playback.
        self.assertEqual(
            player_url(13),
            "https://tv.magenta.at/player/live?channelNumber=13",
        )
        for number in (0, -1, True, "13", 100000):
            with self.subTest(number=number), self.assertRaises(MagentaMappingError):
                player_url(number)

    def test_provider_requires_explicit_player_mapping(self):
        with self.assertRaises(UnmappedMagentaChannel):
            MagentaProvider({}).resolve("orf1")

        # This deliberately synthetic mapping exercises the adapter only; it
        # is not a default catalog or a real channel/player association.
        result = MagentaProvider(
            {"fixture-channel": {
                "guide_name": "Fixture Channel", "player_channel_number": 9876
            }}
        ).resolve("fixture-channel")
        self.assertEqual(
            result.url, "https://tv.magenta.at/player/live?channelNumber=9876"
        )
        self.assertEqual(result.browser_policy, "magenta")

    def test_registered_provider_loads_mapping_and_routes_to_official_player(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "channels.json"
            path.write_text(json.dumps({"channels": {"orf1": {
                "player_channel_number": 711
            }}}), encoding="utf-8")
            registry = default_provider_registry(magenta_mapping_path=path)
            result = registry.resolve({"engine": "browser", "provider": "magenta",
                                       "channel": "orf1"})
        self.assertEqual(result["url"],
                         "https://tv.magenta.at/player/live?channelNumber=711")
        self.assertEqual(result["browser_policy"], "magenta")

    def test_magenta_onboarding_is_reported_as_provider_access_required(self):
        policy = MagentaBrowserPolicy()
        decision = policy.evaluate({"magentaOnboarding": True})
        self.assertEqual(decision.status,
                         PlaybackStatus("unavailable", "provider_access_required"))
        self.assertIsNone(policy.evaluate({"magentaOnboarding": False}))

    def test_provider_json_load_and_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "magenta.json"
            config.write_text(
                json.dumps({"channels": {"orf1": {
                    "guide_name": "ORF 1 HD", "player_channel_number": 11
                }}}),
                encoding="utf-8",
            )
            self.assertTrue(
                MagentaProvider.from_json(config).resolve("orf1").url.endswith(
                    "channelNumber=11"
                )
            )

            invalid_mappings = (
                {"channels": {"orf1": {"player_channel_number": True}}},
                {"channels": {"orf1": {
                    "player_channel_number": 11,
                    "url": "https://example.invalid/stream",
                }}},
                {"channels": {"orf1": {
                    "player_channel_number": 11, "experimental": "yes"
                }}},
            )
            for payload in invalid_mappings:
                with self.subTest(payload=payload):
                    config.write_text(json.dumps(payload), encoding="utf-8")
                    with self.assertRaises(MagentaMappingError):
                        MagentaProvider.from_json(config)

    def test_experimental_player_mapping_is_loaded_and_marked_unverified(self):
        mapping = Path(__file__).parents[1] / "config/magenta-channels.experimental.json"
        provider = MagentaProvider.from_json(mapping)
        self.assertEqual(
            provider.resolve("magenta-atv").url,
            "https://tv.magenta.at/player/live?channelNumber=13",
        )
        self.assertEqual(
            provider.resolve("magenta-orf1").url,
            "https://tv.magenta.at/player/live?channelNumber=11",
        )
        self.assertTrue(provider._channels["magenta-atv"].experimental)
        self.assertTrue(provider._channels["magenta-orf1"].experimental)

    def test_empty_provider_json_is_safe_and_does_not_invent_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "empty.json"
            config.write_text('{"channels": {}}', encoding="utf-8")
            with self.assertRaises(UnmappedMagentaChannel):
                MagentaProvider.from_json(config).resolve("orf1")


if __name__ == "__main__":
    unittest.main()
