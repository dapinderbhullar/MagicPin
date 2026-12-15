"""Bound requests before JSON decoding, including chunked bodies."""

from fastapi.responses import JSONResponse


class RequestBoundary:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST":
            return await self.app(scope, receive, send)

        async def reject(code, reason):
            return await JSONResponse(
                {
                    "accepted": False,
                    "reason": reason,
                    "details": "Expected a bounded UTF-8 JSON request",
                },
                code,
            )(scope, receive, send)

        headers = dict(scope["headers"])
        mime = headers.get(b"content-type", b"").split(b";")[0].lower().strip()
        if (
            scope["path"] != "/v1/teardown"
            and mime != b"application/json"
            and not mime.endswith(b"+json")
        ):
            return await reject(415, "invalid_content_type")
        body = bytearray()
        while True:
            msg = await receive()
            if msg["type"] == "http.disconnect":
                return
            body.extend(msg.get("body", b""))
            if len(body) > 512000:
                return await reject(413, "too_large")
            if not msg.get("more_body"):
                break

        async def replay():
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)
