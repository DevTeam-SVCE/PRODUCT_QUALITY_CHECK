import asyncio
import unittest

from backend.partvision_backend.api.v1.upload_limit import UploadRequestSizeLimitMiddleware


class TestUploadRequestSizeLimitMiddleware(unittest.TestCase):
    def call_asgi(self, app, body_messages, headers=()):
        sent = []
        messages = iter(body_messages)

        async def receive():
            return next(messages)

        async def send(message):
            sent.append(message)

        scope = {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/inspections",
            "headers": list(headers),
            "http_version": "1.1",
            "scheme": "http",
            "server": ("testserver", 80),
            "client": ("testclient", 1234),
            "query_string": b"",
            "root_path": "",
        }

        async def run():
            await app(scope, receive, send)

        asyncio.run(run())
        return sent

    def test_streamed_body_without_content_length_is_counted(self):
        downstream_messages = []

        async def app(_scope, receive, send):
            while True:
                message = await receive()
                downstream_messages.append(message["type"])
                if message["type"] == "http.disconnect" or not message.get("more_body", False):
                    break
            await send({"type": "http.response.start", "status": 400, "headers": []})
            await send({"type": "http.response.body", "body": b"partial"})

        middleware = UploadRequestSizeLimitMiddleware(app, max_request_bytes=5)
        response = self.call_asgi(
            middleware,
            [
                {"type": "http.request", "body": b"123", "more_body": True},
                {"type": "http.request", "body": b"456", "more_body": True},
            ],
        )
        self.assertEqual([message.get("status") for message in response if message["type"] == "http.response.start"],
                         [413])
        body = response[-1]["body"]
        self.assertIn(b"REQUEST_TOO_LARGE", body)
        self.assertNotIn(b"partial", body)
        self.assertEqual(downstream_messages, ["http.request", "http.disconnect"])

    def test_declared_oversized_body_is_rejected_without_calling_application(self):
        called = False

        async def app(_scope, _receive, _send):
            nonlocal called
            called = True

        response = self.call_asgi(
            UploadRequestSizeLimitMiddleware(app, max_request_bytes=5),
            [{"type": "http.request", "body": b"", "more_body": False}],
            headers=[(b"content-length", b"6")],
        )
        self.assertFalse(called)
        self.assertEqual(response[0]["status"], 413)

    def test_unconsumed_body_is_drained_and_counted_before_response_is_sent(self):
        async def app(_scope, _receive, send):
            await send({"type": "http.response.start", "status": 422, "headers": []})
            await send({"type": "http.response.body", "body": b"validation error"})

        response = self.call_asgi(
            UploadRequestSizeLimitMiddleware(app, max_request_bytes=5),
            [
                {"type": "http.request", "body": b"123", "more_body": True},
                {"type": "http.request", "body": b"456", "more_body": False},
            ],
        )
        self.assertEqual(response[0]["status"], 413)
        self.assertNotIn(b"validation error", response[-1]["body"])

    def test_non_upload_requests_are_not_intercepted(self):
        async def app(_scope, _receive, send):
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"live"})

        scope = {
            "type": "http",
            "method": "GET",
            "path": "/health/live",
            "headers": [],
            "http_version": "1.1",
            "scheme": "http",
            "server": ("testserver", 80),
            "client": ("testclient", 1234),
            "query_string": b"",
            "root_path": "",
        }
        sent = []

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            sent.append(message)

        asyncio.run(UploadRequestSizeLimitMiddleware(app, 1)(scope, receive, send))
        self.assertEqual(sent[0]["status"], 200)


if __name__ == "__main__":
    unittest.main()
