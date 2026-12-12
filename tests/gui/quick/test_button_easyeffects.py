"""EasyEffects and the label in the field of a button: its tables as the texts of the lists, and back."""

from xtouch_daemon.config.strip import BaseStripConfig
from xtouch_daemon.gui.domain.schema import options
from xtouch_daemon.gui.quick.forms.buttons import ButtonLogic


def logic() -> ButtonLogic:
    solo = next(option for option in options(BaseStripConfig) if option.name == "solo")
    return ButtonLogic("solo", solo.columns)


def test_a_switch_and_a_preset_go_to_texts_and_back() -> None:
    button = logic()
    value = {
        "press": {"easyeffects": "preset", "preset": "night", "pipeline": "input"},
        "led": {"easyeffects": "effects"},
    }

    texts, kept = button.load(value)
    assert texts["press"] == "easyeffects: preset night"
    assert texts["led"] == "easyeffects: effects"
    assert button.value(texts, kept) == value

    # another preset typed: the pipeline stays; a switch typed instead: the preset goes
    assert button.value({**texts, "press": "easyeffects: preset music"}, kept)["press"] == {  # type: ignore[index]
        "easyeffects": "preset",
        "preset": "music",
        "pipeline": "input",
    }
    assert button.value({**texts, "press": "easyeffects: microphone_monitoring"}, kept)["press"] == {  # type: ignore[index]
        "easyeffects": "microphone_monitoring"
    }
    assert "easyeffects: effects" in [text for text, _ in button.items(button.columns[0])]


def test_a_label_is_typed_text_that_goes_into_the_table() -> None:
    button = logic()
    value = {"press": "loudness", "label": "Even"}

    texts, kept = button.load(value)
    label = next(part for part in button.view(texts, kept)["parts"] if part["name"] == "label")
    assert (texts["label"], label["editable"], label["items"]) == ("Even", True, [])
    assert button.value(texts, kept) == value
    assert "Even" not in button.meaning(texts)
