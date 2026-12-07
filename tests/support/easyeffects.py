"""
A fake EasyEffects: its local socket (`system.easyeffects`) in a directory of the test, with the effects, audio
sharing, microphone monitoring and the presets loaded last as its state. It answers and acts as EasyEffects 8 does.
"""

import asyncio
from pathlib import Path


class FakeEasyEffects:
    """Listens at `path` once `start()`ed; `told` records the lines it got."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.bypass = False
        self.audio_sharing = False
        self.microphone_monitoring = False
        self.presets = {"output": "", "input": ""}
        self.told: list[str] = []
        self._server: asyncio.Server | None = None

    async def start(self) -> None:
        self._server = await asyncio.start_unix_server(self._serve, self.path)

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
        self.path.unlink(missing_ok=True)

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while line := (await reader.readline()).decode():
                self.told.append(line.strip())
                if (answer := self._answer(line.strip())) is not None:
                    writer.write(answer.encode())
                    await writer.drain()
        finally:
            writer.close()

    def _answer(self, line: str) -> str | None:
        match line.split(":"):
            case ["get_global_bypass"]:
                return "1" if self.bypass else "2"
            case ["get_audio_sharing"]:
                return "1" if self.audio_sharing else "2"
            case ["get_microphone_monitoring"]:
                return "1" if self.microphone_monitoring else "2"
            case ["get_last_loaded_preset", pipeline]:
                return f"{self.presets[pipeline]}\n"
            case ["toggle_global_bypass"]:
                self.bypass = not self.bypass
            case ["toggle_audio_sharing"]:
                self.audio_sharing = not self.audio_sharing
            case ["toggle_microphone_monitoring"]:
                self.microphone_monitoring = not self.microphone_monitoring
            case ["load_preset", pipeline, *name]:
                self.presets[pipeline] = ":".join(name)
            case _:
                pass
        return None
