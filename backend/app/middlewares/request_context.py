from contextvars import ContextVar

from starlette.types import ASGIApp, Message, Receive, Scope, Send

request_ip: ContextVar[str | None] = ContextVar("request_ip", default=None)


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        client = scope.get("client")
        token = request_ip.set(client[0] if client else None)

        async def send_with_context(message: Message) -> None:
            await send(message)

        try:
            await self.app(scope, receive, send_with_context)
        finally:
            request_ip.reset(token)
