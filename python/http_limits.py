from collections import OrderedDict, deque
from time import monotonic
from starlette.responses import JSONResponse


class ApiLimits:
    """Single-worker API admission control before multipart parsing."""
    def __init__(self, app, authenticate, limit=90, max_body=25 * 1024 * 1024):
        self.app, self.authenticate = app, authenticate
        self.limit, self.max_body = limit, max_body
        self.windows = OrderedDict()
        self.writes = 0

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
        credentials = [v for k, v in scope["headers"] if k.lower() == b"authorization"]
        user = self.authenticate(credentials[0].decode("latin1")) if len(credentials) == 1 else None
        if not user:
            return await reject(401, "Authorized workspace token required")
        scope.setdefault("state", {})["identity"] = user
        write = scope["method"] in {"POST","PUT","PATCH"}
        if write:
            path = scope["path"].rstrip("/")
            if (path == "/api/invoices" or path.endswith("/correction")) and user.role == "reviewer":
                return await reject(403, "Accountant or administrator access required")
            if path.endswith("/decision") and user.role == "accountant":
                return await reject(403, "Reviewer access required")
            size = headers.get(b"content-length", b"")
            if not size.isdigit() or len(size) > 12:
                return await reject(411, "A bounded Content-Length is required")
            declared = int(size)
            if declared > self.max_body:
                return await reject(413, "Request exceeds the upload limit")
            if self.writes >= 4:
                return await reject(429, "Processing capacity reached. Retry later.")
        async def send_private(message):
            if message["type"] == "http.response.start":
                message["headers"] = [*message["headers"], (b"cache-control",b"no-store"),
                                      (b"x-content-type-options",b"nosniff")]
            await send(message)
        if not write:
            return await self.app(scope, receive, send_private)
        self.writes += 1
        try:
            body = bytearray()
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                if len(body) + len(chunk) > declared:
                    return await reject(413, "Received body exceeds declared size")
                body.extend(chunk)
                if not message.get("more_body"):
                    break
            if len(body) != declared:
                return await reject(400, "Incomplete request body")
            async def replay():
                if body:
                    packet = bytes(body)
                    body.clear()
                    return {"type": "http.request", "body": packet}
                return {"type": "http.request", "body": b""}
            await self.app(scope, replay, send_private)
        finally:
            self.writes -= 1
