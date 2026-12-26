"""Provider-owned behavior policies for the reusable Firefox playback engine.

Policies only receive generic video state plus explicitly requested boolean
observations. They never receive or log page text, credentials, or DOM content.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .playback import PlaybackStatus


@dataclass(frozen=True)
class BrowserPolicyDecision:
    status: PlaybackStatus | None = None


class BrowserPolicy(Protocol):
    observation_script: str

    def evaluate(self, observation: dict) -> BrowserPolicyDecision | None: ...
    def activate(self, session, max_focus_tabs: int) -> None: ...
    def can_present(self, fullscreen: bool) -> bool: ...


class GenericBrowserPolicy:
    observation_script = "return {};"

    def evaluate(self, observation):
        return None

    def activate(self, session, max_focus_tabs):
        return None

    def can_present(self, fullscreen):
        return True


class ORFBrowserPolicy(GenericBrowserPolicy):
    """ORF's autoplay prompt and fullscreen startup behavior."""

    observation_script = r"""
      const t = document.body ? document.body.innerText : '';
      return {autoplayPrompt: /automatische wiedergabe|autoplay of videos is disabled|lecture automatique/i.test(t)};
    """

    def evaluate(self, observation):
        return None

    def activate(self, session, max_focus_tabs):
        if not session.focus_player(max_focus_tabs):
            raise RuntimeError("player_focus_failed")
        session.send_key('f')
        session.send_key('Space')

    def can_present(self, fullscreen):
        return bool(fullscreen)


class MagentaBrowserPolicy(GenericBrowserPolicy):
    """Detect the public Magenta onboarding route without reading page text."""

    observation_script = r"""
      return {magentaOnboarding: location.hostname === 'tv.magenta.at' &&
        location.hash.toLowerCase().includes('onboarding')};
    """

    def evaluate(self, observation):
        if observation.get('magentaOnboarding') is True:
            return BrowserPolicyDecision(
                PlaybackStatus('unavailable', 'provider_access_required')
            )
        return None


def default_browser_policies() -> dict[str, BrowserPolicy]:
    return {"orf": ORFBrowserPolicy(), "magenta": MagentaBrowserPolicy()}
