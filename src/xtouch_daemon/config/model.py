"""
The whole configuration: the sections of the daemon and the device, and the channels, states and slots.
"""

from typing import TYPE_CHECKING

from pydantic import PrivateAttr

from xtouch_daemon.config.base import Model
from xtouch_daemon.config.boost import BoostConfig
from xtouch_daemon.config.loudness import LoudnessConfig
from xtouch_daemon.config.metrics import MetricsConfig
from xtouch_daemon.config.sections import (
    BehaviorConfig,
    DeviceConfig,
    FadersConfig,
    HomeAssistantConfig,
    MqttConfig,
    SwitchingConfig,
    VoipConfig,
)
from xtouch_daemon.config.strip import BaseStripConfig
from xtouch_daemon.config.strips import StripConfig
from xtouch_daemon.config.values import Label, MeterPoint
from xtouch_daemon.config.voip_strips import VoipStripConfig

if TYPE_CHECKING:
    from xtouch_daemon.config.slots import SlotsSetup


class Config(Model):
    device: DeviceConfig = DeviceConfig()
    faders: FadersConfig = FadersConfig()
    """How the motors move the faders."""
    behavior: BehaviorConfig = BehaviorConfig()
    aliases: dict[str, Label] = {}  # noqa: RUF012 - a pydantic model, which copies the default
    """
    Names to show on `auto` strips for applications, at most 7 characters: for the name the sound server reports
    (`xtouch-daemon list-apps`), the label, e.g. "Discord" for "WEBRTC VoiceEngine".
    """
    boost: BoostConfig = BoostConfig()
    """Outputs and inputs that get louder, with a limiter that keeps the peaks below full scale."""
    mqtt: MqttConfig | None = None
    """The MQTT broker, needed by `homeassistant` channels and controls."""
    homeassistant: HomeAssistantConfig | None = None
    """The API of Home Assistant, needed by parts that show or set an entity (`{ entity = "..." }`)."""
    switching: SwitchingConfig = SwitchingConfig()
    voip: VoipConfig | None = None
    """The participants of the voice chat, who share the `auto` slots: without the section, its defaults (`bridge`)."""
    loudness: LoudnessConfig = LoudnessConfig()
    """How the even loudness of channels (`loudness`) evens out, by profile."""
    metrics: MetricsConfig = MetricsConfig()
    """The metrics of the daemon for Prometheus, e.g. for a dashboard in Grafana."""
    _slots: SlotsSetup | None = PrivateAttr(default=None)

    @property
    def slots(self) -> SlotsSetup:
        """The channels, states and slots (see `config.slots.setup()`, which every file goes through)."""
        assert self._slots is not None, "parse_config() sets up the slots"
        return self._slots

    def meter_point(self, strip: StripConfig) -> MeterPoint:
        """Where the meter of a strip takes the level: its own `meter_point`, else `behavior.meter_point`."""
        if isinstance(strip, BaseStripConfig | VoipStripConfig) and strip.meter_point is not None:
            return strip.meter_point
        return self.behavior.meter_point
