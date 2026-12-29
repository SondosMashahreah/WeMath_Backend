"""Bound stalled or unending streamed uploads without timing out database commits."""
import asyncio
from time import monotonic

from fastapi import HTTPException
from starlette.requests import ClientDisconnect


async def chunks(request, *, idle=30, total=600):
    stream = request.stream().__aiter__()
    deadline = monotonic() + total
    while True:
        try:
            data = await asyncio.wait_for(stream.__anext__(), min(idle, deadline - monotonic()))
        except StopAsyncIteration:
            return
        except (asyncio.TimeoutError, ClientDisconnect):
            raise HTTPException(408, "توقف رفع الملف. تحققي من الاتصال ثم أعيدي المحاولة.") from None
        yield data


def binary_body(mime, description):
    return {"requestBody": {"required": True, "description": description,
                            "content": {mime: {"schema": {"type": "string", "format": "binary"}}}}}


MEDIA_RESPONSES = {
    200: {"description": "File bytes or a signed playback URL.",
          "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}},
    206: {"description": "Partial file for the requested byte range."},
    416: {"description": "Unsatisfiable range. See Content-Range."},
}
