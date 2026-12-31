"""Optional clamd INSTREAM on a trusted private network. No user-controlled destination."""
import socket
import struct
from time import monotonic

from fastapi import HTTPException
from app.core.config import settings

CHUNK = 65536


def scan(chunks, size):
    if not settings.MEDIA_SCAN_REQUIRED:
        return
    if size > settings.CLAMD_MAX_BYTES:
        raise HTTPException(413, 'يتجاوز الملف حد الفحص الأمني للخادم.')
    deadline = monotonic() + settings.CLAMD_TIMEOUT
    sent = 0
    try:
        with socket.create_connection((settings.CLAMD_HOST, settings.CLAMD_PORT), timeout=4) as conn:
            conn.sendall(b'zINSTREAM\0')
            for block in chunks:
                if not block:
                    continue
                sent += len(block)
                remaining = deadline - monotonic()
                if sent > size or remaining <= 0:
                    raise OSError
                conn.settimeout(min(10, remaining))
                conn.sendall(struct.pack('!I', len(block)))
                conn.sendall(block)
            if sent != size:
                raise OSError
            conn.sendall(b'\0'*4)
            reply = bytearray()
            while not reply.endswith(b'\0'):
                remaining = deadline - monotonic()
                if remaining <= 0 or len(reply) >= 4096:
                    raise OSError
                conn.settimeout(remaining)
                part = conn.recv(1024)
                if not part:
                    raise OSError
                reply.extend(part)
            if reply.endswith(b' FOUND\0'):
                raise HTTPException(415, 'رفض الفحص الأمني الملف. اختاري ملفًا آخر.')
            if reply != b'stream: OK\0':
                raise OSError
    except (OSError, ValueError):
        raise HTTPException(503, 'تعذّر إتمام فحص الملف. لم يُعتمد الرفع. حاولي لاحقًا.') from None


def scan_bytes(data):
    scan((memoryview(data)[i:i+CHUNK] for i in range(0, len(data), CHUNK)), len(data))
