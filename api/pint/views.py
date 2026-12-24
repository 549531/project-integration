import json
import time
from datetime import datetime
from random import randint
from typing import cast

from aiomqtt import Client
from django.http import HttpResponse, JsonResponse, StreamingHttpResponse
from valkey.asyncio import Valkey

from pint.mqtt import mqtt_ensure

# Create your views here.


valkey = Valkey()


async def mqtt_worker(mqtt: Client) -> None:
    async for msg in mqtt.messages:
        stream = msg.topic.value.replace("/", ":")
        payload = {"ts": time.time(), "value": int(msg.payload)}
        # print("xadd", stream, payload)
        await valkey.xadd(stream, payload)


def index(_request):
    return HttpResponse("hi world")


def property(_request, _device_id, _property):
    values = [randint(0, 100) for _ in range(500)]
    return JsonResponse({"values": values})


async def property_live(request, device_id, property):
    mqtt = await mqtt_ensure(mqtt_worker)
    await mqtt.subscribe(f"devices/{device_id}/{property}", 1)

    async def response():
        try:
            cursor = cast(bytes, request.headers["last-event-id"])
        except KeyError:
            cursor = b"-"

        stream = f"devices:{device_id}:{property}"

        msgs = cast(
            list[tuple[bytes, dict[bytes, bytes]]],
            await valkey.xrevrange(stream, "+", cursor, 1024),
        )[::-1]

        while True:
            cursor = msgs[-1][0]

            points = []
            for msg in msgs:
                timestamp = int(float(msg[1][b"ts"].decode()) * 1000)
                value = float(msg[1][b"value"].decode())
                point = {"name": timestamp, "value": [timestamp, value]}
                points.append(point)
            res = {"data": points}

            yield f"""
id: {cursor}
data: {json.dumps(res)}

        """

            batch = cast(
                list[tuple[bytes, list[tuple[bytes, dict[bytes, bytes]]]]],
                await valkey.xread(
                    count=1024,
                    block=1000,
                    streams={stream: cursor},
                ),
            )
            if not batch:
                return
            msgs = batch[0][1]

    return StreamingHttpResponse(
        response(),
        content_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )


async def csv_export(_request, device_id, property):
    async def response():
        stream = f"devices:{device_id}:{property}"

        yield "time,value\n"

        batch = cast(
            list[tuple[bytes, dict[bytes, bytes]]],
            await valkey.xrange(stream, count=10),
        )

        while batch:
            for msg in batch:
                timestamp = float(msg[1][b"ts"])
                time = datetime.fromtimestamp(timestamp).strftime("%F %T")
                value = float(msg[1][b"value"])
                yield f"{time},{value}\n"

            cursor = b"(" + batch[-1][0]
            batch = cast(
                list[tuple[bytes, dict[bytes, bytes]]],
                await valkey.xrange(stream, min=cursor, count=10),
            )

    return StreamingHttpResponse(
        response(),
        content_type="text/csv",
        headers={"Cache-Control": "no-cache"},
    )


async def hourly_statistics(request, device_id, property):
    mqtt = await mqtt_ensure(mqtt_worker)
    await mqtt.subscribe(f"devices/{device_id}/{property}", 1)

    async def response():
        try:
            cursor = cast(bytes, request.headers["last-event-id"])
        except KeyError:
            cursor = b"-"

        stream = f"devices:{device_id}:{property}"

        msgs = cast(
            list[tuple[bytes, dict[bytes, bytes]]],
            await valkey.xrevrange(stream, "+", cursor, 1024),
        )[::-1]

        size = 24
        sum = [0.0] * size
        count = [0.0] * size

        while True:
            cursor = msgs[-1][0]

            for msg in msgs:
                time = datetime.fromtimestamp(float(msg[1][b"ts"])).hour
                value = float(msg[1][b"value"])
                sum[time] += value
                count[time] += 1

            res = [[s / c if c > 0 else 0 for s, c in zip(sum, count)]]
            yield f"""
id: {cursor}
data: {json.dumps({"data": res})}

        """

            batch = cast(
                list[tuple[bytes, list[tuple[bytes, dict[bytes, bytes]]]]],
                await valkey.xread(
                    count=1024,
                    block=1000,
                    streams={stream: cursor},
                ),
            )
            if not batch:
                return
            msgs = batch[0][1]

    return StreamingHttpResponse(
        response(),
        content_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )
