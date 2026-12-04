"""IVR FSM constants — audio URL templates and navigation keys.

Ported from IVRv2/app/fsm/ivr_constants.py.
Storage account URLs are computed lazily from settings.
"""

from __future__ import annotations

from functools import lru_cache

from app.platform.settings import get_settings


@lru_cache(maxsize=1)
def _get_base_urls() -> tuple[str, str]:
    """Return (storage_account_base_url, pull_menu_main_url) from settings."""

    settings = get_settings()
    storage_account_name = settings.azure_storage_account_name
    base = f"https://{storage_account_name}.blob.core.windows.net/"
    pull_menu = f"{base}pull-model-menus/"
    return base, pull_menu


def get_pull_menu_main_url() -> str:
    return _get_base_urls()[1]


def get_content_url() -> str:
    base, _ = _get_base_urls()
    return f"{base}output-container/"


# ---------------------------------------------------------------------------
# Language dialog URLs (relative paths, prepend pull_menu_main_url)
# ---------------------------------------------------------------------------

language_dialog_urls: dict[str, str] = {
    "en": "languageDialog/english/For%20English/{speech_rate}.mp3",
    "kn": "languageDialog/kannada/For%20Kannada/{speech_rate}.mp3",
    "bn": "languageDialog/bengali/For%20Bengali/{speech_rate}.mp3",
    "hi": "languageDialog/hindi/For%20Hindi/{speech_rate}.mp3",
    "ta": "languageDialog/tamil/For%20Tamil/{speech_rate}.mp3",
    "or": "languageDialog/odia/For%20Odia/{speech_rate}.mp3",
    "mr": "languageDialog/marathi/For%20Marathi/{speech_rate}.mp3",
}

speech_rate = "1.0"

reading_content_titles_dialog_url: dict[str, str] = {
    "story": "readingContentTitlesDialog/{language}/story/{speech_rate}.mp3",
    "poem": "readingContentTitlesDialog/{language}/poetry/{speech_rate}.mp3",
    "song": "readingContentTitlesDialog/{language}/music/{speech_rate}.mp3",
    "snippet": "readingContentTitlesDialog/{language}/snippet/{speech_rate}.mp3",
    "riddle": "readingContentTitlesDialog/{language}/riddle/{speech_rate}.mp3",
    "quiz": "readingContentTitlesDialog/{language}/quiz/{speech_rate}.mp3",
    "scramble": "readingContentTitlesDialog/{language}/scramble/{speech_rate}.mp3",
    "theme": "readingContentTitlesDialog/{language}/theme/{speech_rate}.mp3",
}

next4MessageUrls: dict[str, str] = {
    "language": "next4Dialog/{language}/language/{speech_rate}.mp3",
    "story": "next4Dialog/{language}/story/{speech_rate}.mp3",
    "poem": "next4Dialog/{language}/poetry/{speech_rate}.mp3",
    "song": "next4Dialog/{language}/music/{speech_rate}.mp3",
    "scramble": "next4Dialog/{language}/scramble/{speech_rate}.mp3",
    "quiz": "next4Dialog/{language}/quiz/{speech_rate}.mp3",
    "snippet": "next4Dialog/{language}/snippet/{speech_rate}.mp3",
    "riddle": "next4Dialog/{language}/riddle/{speech_rate}.mp3",
    "experience": "next4Dialog/{language}/experience/{speech_rate}.mp3",
    "theme": "next4Dialog/{language}/theme/{speech_rate}.mp3",
}

prev4MessageUrls: dict[str, str] = {
    "language": "prev4Dialog/{language}/language/{speech_rate}.mp3",
    "story": "prev4Dialog/{language}/story/{speech_rate}.mp3",
    "poem": "prev4Dialog/{language}/poetry/{speech_rate}.mp3",
    "song": "prev4Dialog/{language}/music/{speech_rate}.mp3",
    "scramble": "prev4Dialog/{language}/scramble/{speech_rate}.mp3",
    "quiz": "prev4Dialog/{language}/quiz/{speech_rate}.mp3",
    "snippet": "prev4Dialog/{language}/snippet/{speech_rate}.mp3",
    "riddle": "prev4Dialog/{language}/riddle/{speech_rate}.mp3",
    "experience": "prev4Dialog/{language}/experience/{speech_rate}.mp3",
    "theme": "prev4Dialog/{language}/theme/{speech_rate}.mp3",
}

experience_names: dict[str, list] = {
    "english": ["story", "poem", "song", "snippet", "riddle"]
}

experience_dialog_audio_urls: dict[str, str] = {
    "story": "{pullMenu}experiencesDialog/{language}/story/For%20Stories/{speech_rate}.mp3",
    "poem": "{pullMenu}experiencesDialog/{language}/poetry/For%20Rhymes/{speech_rate}.mp3",
    "song": "{pullMenu}experiencesDialog/{language}/music/For%20Songs/{speech_rate}.mp3",
    "keyLearning": "{pullMenu}experiencesDialog/{language}/keyLearning/to%20learn%20phone%20keys/{speech_rate}.mp3",
    "scramble": "{pullMenu}experiencesDialog/{language}/scramble/to%20play%20Scramble%20Game/{speech_rate}.mp3",
    "quiz": "{pullMenu}experiencesDialog/{language}/quiz/to%20play%20quiz/{speech_rate}.mp3",
    "snippet": "{pullMenu}experiencesDialog/{language}/snippet/For%20Snippets/{speech_rate}.mp3",
    "riddle": "{pullMenu}experiencesDialog/{language}/riddle/For%20Riddles/{speech_rate}.mp3",
}

repeat_current_menu_url = "repeatMenuDialog/{language}/To%20repeat%20Current%20Menu/{speech_rate}.mp3"
repeat_content_url = "contentPlayingDialogs/{language}/toRepeatContent/{speech_rate}.mp3"
exit_content_url = "contentPlayingDialogs/{language}/toExitContent/{speech_rate}.mp3"
go_to_previous_menu_message_url = "previousMenuDialog/{language}/To%20go%20to%20Previous%20Menu/{speech_rate}.mp3"
press_key_message_url = "pressKeysDialog/{language}/{key}/{speech_rate}.mp3"
audio_going_to_be_played_dialog_url = "audioDialogs/{language}/audioGoingToBePlayedDialog/{speech_rate}.mp3"
audio_finished_message_url = "audioDialogs/{language}/audioFinishedDialog/{speech_rate}.mp3"

# Navigation key constants
number_of_categories_listed_in_one_state = 7
next_n_categories_key = "#"
previous_n_categories_key = "*"
previous_category_level_key = "9"
repeat_current_categories_key = "8"

content_attributes = [
    {"category": "language", "level": 0, "id": "LA"},
    {"category": "theme", "level": 1, "id": "TH"},
    {"category": "type", "level": 2, "id": "EX"},
    {"category": "title", "level": 3, "id": "TI"},
]
