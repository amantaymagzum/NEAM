"""Bound JSON uploads before FastAPI parses them, including chunked requests."""
from starlette.responses import JSONResponse


class BodyLimit:
    def __init__(self, app, maximum=29 * 1024 * 1024):
        self.app, self.maximum = app, maximum

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope['method'] not in ('POST', 'PUT', 'PATCH'):
            return await self.app(scope, receive, send)
        parts, size = [], 0
        while True:
            msg = await receive()
            if msg['type'] == 'http.disconnect':
                return
            size += len(msg.get('body', b''))
            if size > self.maximum:
                return await JSONResponse({'detail': 'Слишком большой запрос с фотографиями'}, status_code=413)(scope, receive, send)
            parts.append(msg)
            if not msg.get('more_body', False):
                break
        iterator = iter(parts)

        async def replay():
            try:
                return next(iterator)
            except StopIteration:
                return await receive()

        await self.app(scope, replay, send)
