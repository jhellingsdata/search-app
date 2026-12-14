"""Stand-ins for clients at the system boundary: HTTP sessions and S3."""

import io
import json

from botocore.exceptions import ClientError


class FakeResponse:
    def __init__(self, body, status=200, headers=None):
        self._body, self.status_code, self.headers = body, status, headers or {}

    def json(self):
        return json.loads(self._body) if isinstance(self._body, str) else self._body

    @property
    def text(self):
        return self._body if isinstance(self._body, str) else json.dumps(self._body)

    @property
    def content(self):
        return self._body if isinstance(self._body, bytes) else self.text.encode()

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    """Answers GET requests from a list of responses, in order, and records what was asked for."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def get(self, url, params=None, **kwargs):
        self.requests.append((url, params))
        return self.responses.pop(0)


class FakeWeb:
    """Answers GET requests by URL (ignoring query parameters), and counts them. A route whose
    answer is an exception raises it, as a failed connection would."""

    def __init__(self, routes: dict):
        self.routes = dict(routes)
        self.requested = []
        self.headers_sent = {}  # url -> the extra headers of its latest request

    def get(self, url, params=None, headers=None, **kwargs):
        self.requested.append(url)
        self.headers_sent[url] = headers or {}
        answer = self.routes[url]
        if isinstance(answer, Exception):
            raise answer
        return answer


class FakeS3:
    """An in-memory S3 that honours put_object's IfMatch and IfNoneMatch conditions, as S3 does."""

    class exceptions:
        NoSuchKey = type("NoSuchKey", (ClientError,), {})

    def __init__(self):
        self.objects = {}  # (bucket, key) -> (body, etag, other put_object arguments)
        self._versions = 0

    def get_object(self, Bucket, Key):
        if (Bucket, Key) not in self.objects:
            raise self.exceptions.NoSuchKey({"Error": {"Code": "NoSuchKey", "Message": "Not found"}}, "GetObject")
        body, etag, _ = self.objects[Bucket, Key]
        return {"Body": io.BytesIO(body), "ETag": etag}

    def put_object(self, Bucket, Key, Body, IfMatch=None, IfNoneMatch=None, **kwargs):
        existing = self.objects.get((Bucket, Key))
        if (IfNoneMatch == "*" and existing) or (IfMatch is not None and (not existing or existing[1] != IfMatch)):
            raise ClientError(
                {"Error": {"Code": "PreconditionFailed", "Message": "At least one of the pre-conditions you specified did not hold"},
                 "ResponseMetadata": {"HTTPStatusCode": 412}},
                "PutObject",
            )
        self._versions += 1
        etag = f'"etag-{self._versions}"'
        self.objects[Bucket, Key] = (Body, etag, kwargs)
        return {"ETag": etag}


class FakeSES:
    """Records the emails it's asked to send."""

    def __init__(self):
        self.sent = []

    def send_email(self, **message):
        self.sent.append(message)
        return {"MessageId": f"message-{len(self.sent)}"}


class FakeSSM:
    def __init__(self, parameters: dict):
        self.parameters = parameters

    def get_parameter(self, Name):
        return {"Parameter": {"Name": Name, "Value": self.parameters[Name]}}
