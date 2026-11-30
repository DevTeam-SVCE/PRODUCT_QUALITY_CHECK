"""Streaming request-size guard for the inspection multipart endpoint."""
import json
import logging

from starlette.types import ASGIApp, Message, Receive, Scope, Send


log = logging.getLogger(__name__)


class UploadRequestSizeLimitMiddleware:
    def __init__(self, app: ASGIApp, max_request_bytes: int):
        self.app = app
        self.max_request_bytes = max_request_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope.get("method") != "POST"
            or scope.get("path") != "/api/v1/inspections"
        ):
            await self.app(scope, receive, send)
            return

        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        content_length = headers.get(b"content-length")
        if content_length is not None:
            try:
                declared_size = int(content_length)
            except ValueError:
                declared_size = None
            if declared_size is not None and declared_size > self.max_request_bytes:
                await self._reject(send)
                return

        received_bytes = 0
        exceeded = False
        request_complete = False
        response_messages: list[Message] = []

        async def limited_receive() -> Message:
            nonlocal received_bytes, exceeded, request_complete
            message = await receive()
            if message["type"] == "http.request":
                received_bytes += len(message.get("body", b""))
                request_complete = not message.get("more_body", False)
                if received_bytes > self.max_request_bytes:
                    exceeded = True
                    return {"type": "http.disconnect"}
            return message

        async def guarded_send(message: Message) -> None:
            response_messages.append(message)

        downstream_error = None
        try:
            await self.app(scope, limited_receive, guarded_send)
        except Exception:
            if not exceeded:
                raise
            log.info("Request body limit exceeded while parsing inspection upload")

        if not exceeded:
            while not request_complete:
                try:
                    message = await receive()
                except StopAsyncIteration:
                    break
                except StopIteration:
                    break
                if message["type"] == "http.disconnect":
                    break
                if message["type"] != "http.request":
                    continue
                received_bytes += len(message.get("body", b""))
                if received_bytes > self.max_request_bytes:
                    exceeded = True
                    break
                request_complete = not message.get("more_body", False)
                if request_complete:
                    break

        if exceeded:
            await self._reject(send)
            return
        for message in response_messages:
            await send(message)

    @staticmethod
    async def _reject(send: Send) -> None:
        body = json.dumps(
            {
                "error_code": "REQUEST_TOO_LARGE",
                "message": "The multipart request exceeds the configured request-size limit.",
            }
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
