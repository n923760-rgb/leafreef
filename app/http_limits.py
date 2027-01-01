"""Streaming JSON body size cap (pure ASGI middleware)."""
from fastapi import Request
from fastapi.responses import JSONResponse

from .security_headers import apply_security_headers

MAX_JSON_BODY_BYTES = 256 * 1024


class JsonBodyLimitMiddleware:
    """Streaming 256 KiB cap on JSON request bodies (pure ASGI).

    Counts bytes as they arrive, so a chunked body without Content-Length
    cannot bypass the cap. Reading stops as soon as the cap is exceeded and
    the client gets 413 before routing/parsing; bodies within the cap are
    replayed downstream unchanged. Multipart uploads are not JSON and keep
    their own 3 MiB cap in the upload handler.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get('type') != 'http' or scope.get('method') not in {'POST', 'PUT', 'PATCH'}:
            await self.app(scope, receive, send)
            return
        headers = {k.decode('latin-1').lower(): v.decode('latin-1')
                   for k, v in scope.get('headers', [])}
        if 'application/json' not in headers.get('content-type', '').lower():
            await self.app(scope, receive, send)
            return
        buffered = []
        total = 0
        while True:
            message = await receive()
            if message['type'] == 'http.disconnect':
                return
            if message['type'] != 'http.request':
                buffered.append(message)
                continue
            total += len(message.get('body', b''))
            if total > MAX_JSON_BODY_BYTES:
                response = apply_security_headers(
                    Request(scope),
                    JSONResponse({'detail': 'حجم الطلب أكبر من الحد المسموح'}, status_code=413))
                await response(scope, receive, send)
                return
            buffered.append(message)
            if not message.get('more_body'):
                break
        replay = iter(buffered)

        async def replay_receive():
            try:
                return next(replay)
            except StopIteration:
                return await receive()

        await self.app(scope, replay_receive, send)
