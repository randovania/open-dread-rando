from __future__ import annotations

import re
import typing

from adam_tts import silent_station, synthesize_station
from mercury_engine_data_structures.formats import Txt

from open_dread_rando.logger import LOG

if typing.TYPE_CHECKING:
    from open_dread_rando.patcher_editor import PatcherEditor

# We want to edit all the localization files, not just english
ALL_TEXT_FILES = {
    "eu_dutch.txt",
    "eu_french.txt",
    "eu_german.txt",
    "eu_italian.txt",
    "eu_spanish.txt",
    "japanese.txt",
    "korean.txt",
    "russian.txt",
    "simplified_chinese.txt",
    "traditional_chinese.txt",
    "us_english.txt",
    "us_french.txt",
    "us_spanish.txt",
}


def patch_text(editor: PatcherEditor, key: str, value: str):
    for text_file in ALL_TEXT_FILES:
        text = editor.get_file(f"system/localization/{text_file}", Txt)
        text.strings[key] = value


def get_text(editor: PatcherEditor, key: str, text_file: str = "us_english.txt") -> str:
    text = editor.get_file(f"system/localization/{text_file}", Txt)
    return text.strings[key]


def apply_text_patches(editor: PatcherEditor, patches: dict[str, str]):
    for k, v in patches.items():
        patch_text(editor, k, v)


def _as_pages(text: str | list[str | None]) -> list[str]:
    return [text] if isinstance(text, str) else [page or "" for page in text]


def patch_hints(editor: PatcherEditor, configuration: dict) -> None:
    # patch mission log titles
    for lvl in {"AQUA", "CAVE", "MAGMA", "FOREST", "LAB", "SANC", "SHIP"}:
        mlog_key = f"MLOG_ADAM_{lvl}"
        original = get_text(editor, mlog_key)
        new = original.replace("Adam Briefing", "a hint")
        patch_text(editor, mlog_key, new)

    objective = configuration["objective"]
    for hint in configuration["hints"]:
        ap_actor = editor.resolve_actor_reference(hint["accesspoint_actor"])
        usable = ap_actor.pComponents.USABLE

        # don't lock any doors
        usable.vDoorsToChange = []
        usable.wpThermalDevice = ""

        # The objective patch supplies the SHIP_2 captions and audio for both stations.
        if objective["required_artifacts"] and objective["hints"] and hint["hint_id"] in {"LAB_2", "SHIP_2"}:
            continue

        # update hint text
        hint_id = f"DIAG_ADAM_{hint['hint_id']}"
        pages = {f"{hint_id}_PAGE_{i + 1}": text for i, text in enumerate(_as_pages(hint["text"]))}

        usable.tCaptionList = {hint_id: list(pages) or [f"{hint_id}_PAGE_1"]}
        apply_text_patches(editor, pages)
        patch_hint_audio(editor, hint)


# Stream suffixes follow this order. Slot 6 has no matching localized BLUT.
_VOICE_LOCALES = ("eu_de", "eu_fr", "eu_it", "eu_nl", "eu_ru", "eu_sp", None, "us_en", "us_fr", "us_sp")


def _spoken_text(text: str) -> str:
    text = re.sub(r"\{c\d+\}", "", text).replace("|", " ").strip()
    return text if re.search(r"[a-zA-Z0-9]", text) else ""


def patch_hint_audio(editor: PatcherEditor, hint: dict) -> None:
    mode = hint["audio"]
    if mode == "original":
        return

    captions = _as_pages(hint["text"]) or [""]
    overrides = _as_pages(hint.get("tts_override", []))
    for i, caption in enumerate(captions):
        key = f"DIAG_ADAM_{hint['hint_id']}_PAGE_{i + 1}"
        stem = key.lower()
        if not editor.does_asset_exists(f"system/luts/adam/us_en/{stem}.blut"):
            LOG.warning("No Network Station voice slot for %s", key)
            continue

        if mode == "muted":
            _replace_hint_audio(editor, stem, *silent_station())
        elif mode == "adam_tts":
            override = overrides[i] if i < len(overrides) else ""
            text = _spoken_text(override) or _spoken_text(caption)
            if not text:
                raise ValueError(f"No pronounceable text for {key}")
            _replace_hint_audio(editor, stem, *synthesize_station(text))


def _replace_hint_audio(editor: PatcherEditor, stem: str, audio: bytes, lut: bytes) -> None:
    for index, language in enumerate(_VOICE_LOCALES):
        if language:
            suffix = f"_{index}" if index else ""
            editor.replace_asset(f"sounds/streams/{stem}.dspadpcm{suffix}.bfstm", audio)
            editor.replace_asset(f"system/luts/adam/{language}/{stem}.blut", lut)


_PROJECT_MEMBERS = {
    "Project Leads": [
        "Henrique 'Darkszero' Gemignani",
        "duncathan_salt",
    ],
    "Game Patching": [
        "stuckpixel",
        "ScorelessPine",
        "Arcanox",
        "Migs",
        "hyperbola0",
        "Thanatos",
        "M10",
    ],
    "Logic Database": [
        "KirbymastaH",
        "Dyceron",
        "XenoWars",
        "Hugoshido",
        "Tyranisaur",
        "M10",
        "Arcanox",
    ],
    "Additional Art": [
        "BigSharksZ",
        "SkyTheLucario",
        "tezar tantular",
        "hyperbola0",
        "Font Awesome",
        "M10",
        "Tyler Herr",
    ],
    "     ": [
        "With contributions from many others.",
    ],
}


def patch_credits(editor: PatcherEditor, spoiler_log: dict[str, str]):
    text = editor.get_file("system/localization/credits.txt", Txt)
    ordered_credits = list(text.strings.items())

    rando_credits = [
        ("Randomizer Credits", "_TITLE"),
    ]

    for group, group_members in _PROJECT_MEMBERS.items():
        rando_credits.append((group, "_SUBTITLE"))
        for member in group_members:
            rando_credits.append((member, ""))

    if spoiler_log:
        rando_credits.append(("     ", "_SUBTITLE"))
        rando_credits.append(("Major Item Locations", "_TITLE"))
        for item, loc in spoiler_log.items():
            rando_credits.append((item, "_SUBTITLE"))
            rando_credits.append((loc, ""))

    rando_credits.append(("     ", "_SUBTITLE"))

    ordered_credits[1:1] = [(f"CREDIT_R_{i:03}{prefix}", item) for i, (item, prefix) in enumerate(rando_credits)]
    text.strings = {k: v for k, v in ordered_credits}
