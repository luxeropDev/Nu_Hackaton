from fastapi import HTTPException
from starlette.types import ASGIApp, Receive, Scope, Send

from .config import MAX_UPLOAD_SIZE


class RequestSizeLimit:
    """Enforce limits on streamed/chunked bodies before multipart spooling."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = (
            MAX_UPLOAD_SIZE + 1024 * 1024
            if scope["path"].endswith(("/media", "/recordings"))
            else 2 * 1024 * 1024
        )
        consumed = 0

        async def limited_receive():
            nonlocal consumed
            message = await receive()
            if message["type"] == "http.request":
                consumed += len(message.get("body", b""))
                if consumed > limit:
                    raise HTTPException(
                        413,
                        detail={
                            "code": "REQUEST_TOO_LARGE",
                            "message": "Превышен допустимый размер запроса.",
                        },
                    )
            return message

        await self.app(scope, limited_receive, send)
