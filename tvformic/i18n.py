"""Small built-in translation catalog."""

_TRANSLATIONS = {
    "fr": {
        "app.title": "tv-formic",
        "playback.unavailable": "Indisponible",
        "playback.loading": "Chargement…",
        "menu.home": "Accueil",
        "menu.channels": "Chaînes",
        "title": "tv-formic",
        "playing": "Lecture simulée",
        "available": "Simulation prête",
        "unavailable": "Indisponible",
        "unknown": "Inconnu",
        "stale": "Statut à actualiser",
        "loading": "Chargement…",
        "connecting": "Connexion à",
        "simulated": "Simulation · aucune chaîne en direct",
        "help_menu": "Naviguez avec les flèches et confirmez avec Entrée.",
        "help_playing": "Page précédente / suivante : changer de chaîne · Accueil : menu",
        "help_unavailable": "Retour automatique aux chaînes…",
        "direct_mode": "Mode TV · sources directes",
        "direct_playing": "Lecture en cours",
        "direct_available": "Disponible",
        "unsupported": "Cette source n’est pas encore prise en charge",
        "help_unsupported": "Accueil : revenir au menu",
        "manual": "Lecture à confirmer dans le lecteur",
        "browser_unavailable": "Firefox n’est pas prêt",
        "help_manual": "Sélectionnez Lecture ou appuyez sur Espace · Accueil : menu",
        "help_unknown": "Entrée : réessayer · Accueil : revenir aux chaînes",
        "help_browser": "Entrée : réessayer · Accueil : revenir aux chaînes",
        "connected": "Connecté",
        "disconnected": "Déconnecté",
    },
    "de": {
        "app.title": "tv-formic",
        "playback.unavailable": "Nicht verfügbar",
        "playback.loading": "Wird geladen…",
        "menu.home": "Startseite",
        "menu.channels": "Sender",
        "title": "tv-formic",
        "playing": "Simulierte Wiedergabe",
        "available": "Simulation bereit",
        "unavailable": "Nicht verfügbar",
        "unknown": "Unbekannt",
        "stale": "Status veraltet",
        "loading": "Wird geladen…",
        "connecting": "Verbindung zu",
        "simulated": "Simulation · kein Live-TV",
        "help_menu": "Mit den Pfeiltasten navigieren und mit Eingabe bestätigen.",
        "help_playing": "Bild auf / ab: Sender wechseln · Home: Menü",
        "help_unavailable": "Automatische Rückkehr zur Senderübersicht…",
        "direct_mode": "TV-Modus · direkte Quellen",
        "direct_playing": "Wiedergabe läuft",
        "direct_available": "Verfügbar",
        "unsupported": "Diese Quelle wird noch nicht unterstützt",
        "help_unsupported": "Home: zurück zum Menü",
        "manual": "Wiedergabe im Player bestätigen",
        "browser_unavailable": "Firefox ist nicht bereit",
        "help_manual": "Wiedergabe wählen oder Leertaste drücken · Home: Menü",
        "help_unknown": "Eingabe: erneut versuchen · Home: zurück zur Senderübersicht",
        "help_browser": "Eingabe: erneut versuchen · Home: zurück zur Senderübersicht",
        "connected": "Verbunden",
        "disconnected": "Getrennt",
    },
}


def translate(key: str, language: str) -> str:
    """Translate *key*, falling back to French and then to the key itself."""
    lang = language.lower() if isinstance(language, str) else ""
    return _TRANSLATIONS.get(lang, {}).get(
        key, _TRANSLATIONS["fr"].get(key, key)
    )
