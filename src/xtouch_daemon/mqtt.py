"""
The connection to the MQTT broker of Home Assistant, for `homeassistant` strips: it announces their entities by MQTT
discovery, passes the commands of Home Assistant to them and publishes their states.

The entities are those of haad-mqtt-autodiscovery, and work as in haad: a state is published (retained), and only
the copy that comes back from the broker changes the entity. So after a (re)connect, the retained states restore
what Home Assistant set last; entities that have none yet get their default.
"""

import asyncio
import contextlib
import json
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Mapping
from typing import Any, Protocol, Self

import aiomqtt
from haad_mqtt_autodiscovery import MQTTDevice
from haad_mqtt_autodiscovery.entity import MQTTEntity

from xtouch_daemon import __version__
from xtouch_daemon.config.sections import MqttConfig
from xtouch_daemon.system.tasks import contained

_LOGGER = logging.getLogger(__name__)

RECONNECT_DELAY = 5.0
ONLINE = "online"
OFFLINE = "offline"

type Watcher = Callable[[MQTTEntity], None]
type CommandWatcher = Callable[[str], None]


class MqttClient(Protocol):
    """The parts of `aiomqtt.Client` the bridge uses."""

    @property
    def messages(self) -> AsyncIterator[aiomqtt.Message]: ...

    async def __aenter__(self) -> Self: ...

    def __aexit__(self, exc_type: Any, exc: Any, tb: Any, /) -> Awaitable[Any]: ...

    def publish(self, topic: str, payload: str, *, retain: bool = False) -> Awaitable[None]: ...

    def subscribe(self, topic: str) -> Awaitable[Any]: ...

    def unsubscribe(self, topic: str) -> Awaitable[Any]: ...


type ClientFactory = Callable[..., MqttClient]


class MqttBridge:
    """
    Implements haad-mqtt-autodiscovery's `MQTTManagerProtocol`. `set_entities()` gives it the entities of the current
    configuration with their defaults; `watch()` calls back when an entity changed (also for the retained state on
    connect, unlike the entities' own listeners).
    """

    def __init__(self, config: MqttConfig, client_factory: ClientFactory = aiomqtt.Client):
        self.config = config
        # resolved now, so a missing password file stops the daemon right away
        self._password = config.resolve_password()
        self._client_factory = client_factory
        self._client: MqttClient | None = None
        self._entities: dict[str, tuple[MQTTEntity, str | None]] = {}
        self._announced: dict[str, MQTTEntity] = {}
        """
        The entities whose discovery the broker keeps from this daemon: those of the configuration, and during a preview
        also those of the file that the preview does not have.
        """
        self._committed: set[str] = set()
        """The unique ids of the entities of the last configuration that was no preview."""
        self._watchers: dict[str, Watcher] = {}
        self._command_watchers: dict[str, CommandWatcher] = {}
        self._handlers: dict[str, Callable[[str, bool], Any]] = {}
        self._available = False
        self._sync_token: str | None = None
        self._entities_lock = asyncio.Lock()
        self._updates: set[asyncio.Task[None]] = set()
        """The changes of the entities under way (see `set_entities()`)."""
        self.ready = False
        """Connected, and the retained states are in: what the entities show is what Home Assistant set."""
        self.error: str | None = None
        """Why the last attempt to connect failed or the connection ended; None while connected and before that."""
        self.on_connection: Callable[[bool], None] = lambda connected: None
        self.on_change: Callable[[], None] = lambda: None
        """Called when the connection, `ready`, `error` or the entities changed: for the live view."""
        self.device = MQTTDevice(
            identifiers=[f"xtouch_daemon_{config.namespace}"],
            name=config.device_name,
            manufacturer="Behringer",
            model=f"X-Touch Extender (xtouch-daemon {__version__})",
        )

    @property
    def availability_topic(self) -> str:
        return f"xtouch-daemon/{self.config.namespace}/availability"

    @property
    def sync_topic(self) -> str:
        return f"xtouch-daemon/{self.config.namespace}/sync"

    @property
    def connected(self) -> bool:
        return self._client is not None

    @property
    def entity_count(self) -> int:
        """The entities of the configuration, announced to Home Assistant while connected."""
        return len(self._entities)

    # -- the entities ---------------------------------------------------------------------------------------------

    def watch(self, entity: MQTTEntity, watcher: Watcher) -> None:
        self._watchers[entity.unique_id] = watcher

    def watch_commands(self, entity: MQTTEntity, watcher: CommandWatcher) -> None:
        """
        Calls back with every command Home Assistant sends to the entity (not with retained ones, which are old), before
        the entity handles it.
        """
        self._command_watchers[entity.unique_id] = watcher

    def unwatch(self, entity: MQTTEntity) -> None:
        self._watchers.pop(entity.unique_id, None)
        self._command_watchers.pop(entity.unique_id, None)

    def bind(self, entities: Iterable[MQTTEntity]) -> None:
        """
        Lets the entities publish through the bridge: at once when a mixer is made, whose strips publish their state
        (e.g. the choice of an output) before `set_entities()` runs.
        """
        for entity in entities:
            entity.discovery_prefix = self.config.discovery_prefix
            entity.bind_manager(self)

    async def set_entities(self, entities: Mapping[MQTTEntity, str | None], preview: bool = False) -> None:
        """
        `_set_entities()` one at a time, each to its end: a mixer that is replaced meanwhile (its task cancelled) must
        not cut its unsubscribes short (aiomqtt loses track of their acknowledgements and logs errors), and the next
        one starts from what the broker has.
        """
        task = asyncio.create_task(self._set_entities_in_turn(entities, preview), name="mqtt entities")
        self._updates.add(task)
        task.add_done_callback(self._updates.discard)
        await asyncio.shield(task)

    async def _set_entities_in_turn(self, entities: Mapping[MQTTEntity, str | None], preview: bool) -> None:
        async with self._entities_lock:
            await self._set_entities(entities, preview)

    async def _set_entities(self, entities: Mapping[MQTTEntity, str | None], preview: bool) -> None:
        """
        The entities of the configuration, with the state each gets while it has none (None: no default). Entities
        that are not there anymore are removed from Home Assistant.

        A `preview` (the GUI's live preview, see `Daemon.preview()`) removes nothing: the entities it does not have
        stay in Home Assistant with their state, only nothing drives them, so going back to the file restores them
        as they were (removing them would delete them from Home Assistant's entity registry and break what uses
        them meanwhile). The next configuration that is no preview removes what it does not have; entities that
        only a preview had also lose the state they left on the broker.
        """
        previous = self._entities
        self._entities = {entity.unique_id: (entity, default) for entity, default in entities.items()}
        self.on_change()
        self.bind(entities)
        committed = self._committed
        if not preview:
            self._committed = set(self._entities)
        if self._client is None:
            return
        for entity, _ in previous.values():
            await self._unsubscribe(self._client, entity)
        if not preview:
            for unique_id, entity in list(self._announced.items()):
                if unique_id not in self._entities:
                    await self._remove(self._client, entity, leftover=unique_id not in committed)
        await self._announce(self._client)

    async def set_state(self, entity: MQTTEntity, state: str) -> None:
        if self._client is None:
            _LOGGER.debug(f"Not connected, dropping the state of {entity.entity_id}")
            return
        try:
            await self._client.publish(entity.state_topic, state, retain=entity.retain_state)
        except aiomqtt.MqttError as e:
            # the connection is gone: run() notices and connects again
            _LOGGER.debug(f"Can't publish the state of {entity.entity_id}: {e}")

    async def set_attributes(self, entity: MQTTEntity, attributes: str) -> None:
        if self._client is None:
            return
        try:
            await self._client.publish(entity.json_attributes_topic, attributes, retain=True)
        except aiomqtt.MqttError as e:
            # the connection is gone: run() notices and connects again
            _LOGGER.debug(f"Can't publish the attributes of {entity.entity_id}: {e}")

    async def set_available(self, available: bool) -> None:
        """Whether the entities can be used (the device is connected); Home Assistant greys them out otherwise."""
        self._available = available
        if self._client is None:
            return
        try:
            await self._client.publish(self.availability_topic, ONLINE if available else OFFLINE, retain=True)
        except aiomqtt.MqttError as e:
            # the connection is gone: the next one publishes it (see `_follow()`)
            _LOGGER.debug(f"Can't publish the availability: {e}")

    # -- the connection -------------------------------------------------------------------------------------------

    async def run(self) -> None:
        was_connected = True
        will = aiomqtt.Will(self.availability_topic, OFFLINE, retain=True)
        while True:
            try:
                async with self._client_factory(
                    hostname=self.config.host,
                    port=self.config.port,
                    username=self.config.username,
                    password=self._password,
                    identifier=f"xtouch-daemon-{self.config.namespace}-{uuid.uuid4().hex[:8]}",
                    will=will,
                ) as client:
                    _LOGGER.info(f"Connected to the MQTT broker {self.config.host}:{self.config.port}")
                    was_connected = True
                    self.error = None
                    self.on_change()
                    await self._follow(client)
            except aiomqtt.MqttError as e:
                self.error = str(e)
                self.on_change()
                if was_connected:
                    _LOGGER.warning(f"Lost the MQTT broker ({e}), connecting again every {RECONNECT_DELAY:.0f}s")
                was_connected = False
            finally:
                if self._client is not None:
                    self._client = None
                    self.ready = False
                    self.on_connection(False)
                    self.on_change()
            await asyncio.sleep(RECONNECT_DELAY)

    async def _follow(self, client: MqttClient) -> None:
        self._client = client
        self.on_change()
        await client.subscribe(self.sync_topic)
        await client.publish(self.availability_topic, ONLINE if self._available else OFFLINE, retain=True)
        await self._announce(client)
        self.on_connection(True)
        self.on_change()
        async for message in client.messages:
            await self._handle(str(message.topic), message.payload.decode(), bool(message.retain))

    async def close(self) -> None:
        """Marks the entities unavailable (the broker would only do so later, by the last will)."""
        for task in list(self._updates):
            task.cancel()
        await asyncio.gather(*self._updates, return_exceptions=True)
        if self._client is not None:
            with contextlib.suppress(aiomqtt.MqttError):
                await self._client.publish(self.availability_topic, OFFLINE, retain=True)

    async def _announce(self, client: MqttClient) -> None:
        """Publishes the discovery of every entity, subscribes to its topics, then waits for the retained states."""
        self._handlers = {}
        for unique_id, (entity, _) in self._entities.items():
            await client.publish(entity.config_topic, json.dumps(self._discovery(entity)), retain=True)
            self._announced[unique_id] = entity
            command_topic = getattr(entity, "command_topic", None)
            if command_topic is not None:
                self._handlers[command_topic] = self._command_handler(entity)
                await client.subscribe(command_topic)
            if entity.retain_state:
                self._handlers[entity.state_topic] = self._state_handler(entity)
                await client.subscribe(entity.state_topic)
        # the broker sends the retained states before what is published after the subscriptions
        self.ready = False
        self.on_change()
        self._sync_token = uuid.uuid4().hex
        await client.publish(self.sync_topic, self._sync_token)

    async def _unsubscribe(self, client: MqttClient, entity: MQTTEntity) -> None:
        command_topic = getattr(entity, "command_topic", None)
        if command_topic is not None:
            await client.unsubscribe(command_topic)
        if entity.retain_state:
            await client.unsubscribe(entity.state_topic)

    async def _remove(self, client: MqttClient, entity: MQTTEntity, leftover: bool) -> None:
        """Removes an entity from Home Assistant. `leftover`: only a preview had it, so its state goes too."""
        del self._announced[entity.unique_id]
        # an empty configuration removes the entity from Home Assistant
        await client.publish(entity.config_topic, "", retain=True)
        if leftover and entity.retain_state:
            # an empty retained message removes the retained one
            await client.publish(entity.state_topic, "", retain=True)

    def _discovery(self, entity: MQTTEntity) -> dict[str, Any]:
        payload = entity.get_discovery_payload().to_json()
        payload["availability_topic"] = self.availability_topic
        payload["origin"] = {"name": "xtouch-daemon", "sw_version": __version__}
        return payload

    def _command_handler(self, entity: MQTTEntity) -> Callable[[str, bool], Any]:
        async def handle(payload: str, retain: bool) -> None:
            watcher = self._command_watchers.get(entity.unique_id)
            if watcher is not None and not retain:
                watcher(payload)
            await entity.handle_command(payload)  # pyright: ignore[reportAttributeAccessIssue]

        return handle

    def _state_handler(self, entity: MQTTEntity) -> Callable[[str, bool], Any]:
        async def handle(payload: str, retain: bool) -> None:
            await entity.handle_state_sync(payload, retain)
            watcher = self._watchers.get(entity.unique_id)
            if watcher is not None:
                watcher(entity)

        return handle

    async def _handle(self, topic: str, payload: str, retain: bool) -> None:
        if topic == self.sync_topic:
            if payload == self._sync_token:
                await self._seed()
            return
        handler = self._handlers.get(topic)
        if handler is None:
            return
        try:
            await handler(payload, retain)
        except Exception:
            _LOGGER.exception(f"Handling {payload!r} on {topic}")

    async def _seed(self) -> None:
        """Gives the entities without a retained state their default, then tells the strips everything is in."""
        for entity, default in self._entities.values():
            if entity.state is None and default is not None:
                await entity._publish_state(default)  # pyright: ignore[reportPrivateUsage]
        self.ready = True
        self.on_change()
        for entity, _ in self._entities.values():
            watcher = self._watchers.get(entity.unique_id)
            if watcher is not None:
                with contained(f"following {entity.entity_id}"):
                    watcher(entity)
