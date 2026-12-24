import asyncio
import threading
from asyncio.futures import Future
from collections.abc import Callable

from aiomqtt import Client

_mqtt: Client | None
_mqtt_lock = threading.Lock()
_mqtt_ready: Future | None = None


async def _mqtt_thread(mqtt_worker: Callable[[Client], None]):
    global _mqtt
    assert _mqtt_ready
    async with Client("127.0.0.1") as c:
        _mqtt = c
        _mqtt_ready.set_result(True)

        await mqtt_worker(c)


async def mqtt_ensure(mqtt_worker: Callable[[Client], None]) -> Client:
    global _mqtt_ready
    if not _mqtt_ready:
        with _mqtt_lock:
            if not _mqtt_ready:
                _mqtt_ready = Future()
                asyncio.create_task(_mqtt_thread(mqtt_worker))
                await _mqtt_ready
    assert _mqtt
    return _mqtt
