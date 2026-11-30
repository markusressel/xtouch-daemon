"""
Lists of names with presets in the configuration: expanded, and kept as written.
"""

from xtouch_daemon.config.audio_strips import AppsStripConfig
from xtouch_daemon.config.files import parse_config
from xtouch_daemon.slots.model import AppsConfig

PRESETS_CONFIG = """\
[pool.apps]
exclude = ["@music", "notification"]

[channel.web]
type = "apps"
match = ["@browsers", "netsurf"]
label = "Browser"

[state.gaming]
mode = true
apps = ["@games"]
processes = ["@steam-games", "lutris"]
"""


def test_presets_stand_for_their_names_and_keep_how_they_are_written():
    config = parse_config(PRESETS_CONFIG)
    strip = config.slots.channels["web"]
    assert isinstance(strip, AppsStripConfig)
    assert strip.match[0] == "firefox"
    assert strip.match[-1] == "netsurf"
    assert strip.written("match") == ("@browsers", "netsurf")
    # states and pools keep them as written, the slots expand them
    scene = config.slots.scene
    apps = scene.pools["apps"]
    assert isinstance(apps, AppsConfig)
    assert apps.exclude == ("@music", "notification")
    assert scene.states["gaming"].processes == ("@steam-games", "lutris")


def test_the_processes_of_an_apps_strip_are_those_of_its_presets():
    strip = AppsStripConfig(type="apps", match=("@steam-games", "mumble"), label="Games")
    assert strip.process_names == ("reaper", "mumble")
