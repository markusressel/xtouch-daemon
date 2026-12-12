"""
What the mixer remembers between runs, in ~/.config/xtouch-daemon/xtouch-mixer.conf: the sections it folds, the
compact strips, whether it stays on top of other windows, the meters, volumes above 100 %, the applications and
devices whose channels are unlocked, and the size of its window. The theme is the
one of the GUI (`gui/quick/theme.py`), so both windows look alike.
"""

from PyQt6.QtCore import QSettings

from xtouch_daemon.gui.domain.mixer import Section

ORGANIZATION = "xtouch-daemon"
APPLICATION = "xtouch-mixer"


class MixerSettings:
    """See the module."""

    def __init__(self) -> None:
        self._settings = QSettings(ORGANIZATION, APPLICATION)

    def _flag(self, key: str, default: bool) -> bool:
        value = self._settings.value(key, default)
        return value in (True, "true", "1", 1) if not isinstance(value, bool) else value

    @property
    def collapsed(self) -> frozenset[Section]:
        value = self._settings.value("collapsed", "")
        names = str(value).split(",") if value else []
        return frozenset(Section(name) for name in names if name in Section._value2member_map_)

    @collapsed.setter
    def collapsed(self, sections: frozenset[Section]) -> None:
        self._settings.setValue("collapsed", ",".join(sorted(section.value for section in sections)))

    @property
    def folded(self) -> frozenset[str]:
        """The channels whose rows are folded under them (their ids)."""
        value = self._settings.value("folded", "")
        return frozenset(name for name in str(value).split(",") if name) if value else frozenset()

    @folded.setter
    def folded(self, ids: frozenset[str]) -> None:
        self._settings.setValue("folded", ",".join(sorted(ids)))

    @property
    def compact(self) -> bool:
        return self._flag("compact", False)

    @compact.setter
    def compact(self, on: bool) -> None:
        self._settings.setValue("compact", on)

    @property
    def on_top(self) -> bool:
        return self._flag("keepOnTop", False)

    @on_top.setter
    def on_top(self, on: bool) -> None:
        self._settings.setValue("keepOnTop", on)

    @property
    def meters(self) -> bool:
        return self._flag("meters", True)

    @meters.setter
    def meters(self, on: bool) -> None:
        self._settings.setValue("meters", on)

    @property
    def above_unity(self) -> bool:
        """Volumes above 100 %: the bars of streams and devices end at 150 %, else at 100 %."""
        return self._flag("volumeAbove100", True)

    @above_unity.setter
    def above_unity(self, on: bool) -> None:
        self._settings.setValue("volumeAbove100", on)

    @property
    def unlocked(self) -> frozenset[str]:
        """The applications (`app:<name>`) and devices (`device:<node>`) with a volume bar per channel."""
        value = self._settings.value("unlocked", [])
        if isinstance(value, str):
            value = [value] if value else []
        return frozenset(str(each) for each in value or [])

    @unlocked.setter
    def unlocked(self, keys: frozenset[str]) -> None:
        self._settings.setValue("unlocked", sorted(keys))

    def size(self, compact: bool) -> tuple[int, int] | None:
        """The size the window had last in this layout, None for none."""
        value = str(self._settings.value("compactSize" if compact else "size", ""))
        try:
            width, height = (int(part) for part in value.split("x"))
        except ValueError:
            return None
        return width, height

    def set_size(self, compact: bool, width: int, height: int) -> None:
        self._settings.setValue("compactSize" if compact else "size", f"{width}x{height}")
