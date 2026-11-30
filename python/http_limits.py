from collections import OrderedDict, deque
from time import monotonic
from starlette.responses import JSONResponse


class ApiLimits:
    """Single-worker API admission control before multipart parsing."""
    def __init__(self, app, authenticate, limit=90, max_body=25 * 1024 * 1024):
        self.app, self.authenticate = app, authenticate
        self.limit, self.max_body = limit, max_body
        self.windows = OrderedDict()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            return await self.app(scope, receive, send)
        async def reject(code, detail):
            await JSONResponse({"detail": detail}, status_code=code, headers={"Cache-Control":"no-store"})(scope, receive, send)
        now = monotonic()
        key = (scope.get("client") or ("local",))[0]
        window = self.windows.setdefault(key, deque())
        self.windows.move_to_end(key)
        if len(self.windows) > 4096:
            self.windows.popitem(last=False)
        while window and window[0] <= now - 60:
            window.popleft()
        if len(window) >= self.limit:
            return await reject(429, "Request limit reached. Retry in one minute.")
        window.append(now)
        headers = dict(scope["headers"])
        if not self.authenticate(headers.get(b"authorization", b"").decode("latin1")):
            return await reject(401, "Authorized workspace token required")
        if scope["method"] in {"POST","PUT","PATCH"}:
            size = headers.get(b"content-length", b"")
            if not size.isdigit():
                return await reject(411, "A bounded Content-Length is required")
            if int(size) > self.max_body:
                return await reject(413, "Request exceeds the upload limit")
        async def send_private(message):
            if message["type"] == "http.response.start":
                message["headers"] = [*message["headers"], (b"cache-control",b"no-store"),
                                      (b"x-content-type-options",b"nosniff")]
            await send(message)
        await self.app(scope, receive, send_private)
