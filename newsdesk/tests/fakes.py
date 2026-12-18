"""Stand-ins for clients at the system boundary: HTTP sessions and S3."""

import io
import json
import re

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


class FakeClaude:
    """Stands in for the Anthropic client on Bedrock: answers `messages.stream` with a canned
    reply, built as a real SDK Message, and records every request it was sent. The reply can be a
    function of the request, since it refers to news items by the ids the request gave them."""

    def __init__(self, reply=None, *, stop_reason="end_turn", stop_details=None,
                 input_tokens=12_000, output_tokens=3_000):
        self.reply = reply if reply is not None else {"stories": []}
        self.stop_reason, self.stop_details = stop_reason, stop_details
        self.input_tokens, self.output_tokens = input_tokens, output_tokens
        self.requests = []
        self.messages = self

    def stream(self, **request):
        from anthropic.types import Message

        self.requests.append(request)
        reply = self.reply(request) if callable(self.reply) else self.reply
        return _FakeStream(Message.model_validate({
            "id": "msg_test", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": json.dumps(reply)}],
            "stop_reason": self.stop_reason, "stop_sequence": None, "stop_details": self.stop_details,
            "usage": {"input_tokens": self.input_tokens, "output_tokens": self.output_tokens},
        }))


class _FakeStream:
    def __init__(self, message):
        self.message = message

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self.message


# Replies from Claude, for FakeClaude


def news_text(request) -> str:
    return request["messages"][0]["content"]


def sent(request) -> dict[str, str]:
    """The news items in a request to Claude: headline -> the id Claude refers to it by."""
    return {m["headline"]: m["id"] for m in re.finditer(r"^(?P<id>n\d+) · .*\n(?P<headline>.+)$", news_text(request), re.M)}


def sent_releases(request) -> dict[str, str]:
    """The data releases in a request to Claude: title -> the id Claude refers to it by."""
    return {m["title"]: m["id"] for m in re.finditer(r"^(?P<id>d\d+) · .*\n(?P<title>.+)$", news_text(request), re.M)}


def story(headline, *items, economic=True, topic="none", opinion=False, summary="What happened, and why it matters.",
          gist="The point, in one line.", releases=()):
    return {"headline": headline, "gist": gist, "summary": summary, "news_items": list(items),
            "data_releases": list(releases), "economic_angle": economic, "opinion": opinion, "priority_topic": topic}


def replying(*stories, figures=None, notable=()):
    """A reply naming news items by headline and data releases by title; the stand-in swaps in the
    ids the request used. `figures` maps headline releases to their lines, `notable` lists
    (title, why) pairs."""
    def reply(request):
        ids, release_ids = sent(request), sent_releases(request)
        return {
            "stories": [{**s, "news_items": [ids.get(h, h) for h in s["news_items"]],
                         "data_releases": [release_ids.get(r, r) for r in s["data_releases"]]} for s in stories],
            "headline_releases": [{"id": release_ids.get(r, r), "figures": line} for r, line in (figures or {}).items()],
            "notable_releases": [{"id": release_ids.get(r, r), "why": why} for r, why in notable],
        }
    return reply
