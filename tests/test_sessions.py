import asyncio
import json

import httpx

from ulai_api.services.sessions import SessionService


def run(handler, fn):
    async def main():
        async with httpx.AsyncClient(base_url="http://cp", transport=httpx.MockTransport(handler)) as c:
            return await fn(SessionService(c))
    return asyncio.run(main())


def test_create_sends_expiry():
    seen = {}

    def handler(req):
        seen.update(json.loads(req.content))
        return httpx.Response(201, json={"session_id": "s1", "expires_at": "2026-12-14T12:00:00Z", "max_participants": 4})

    info = run(handler, lambda s: s.create_info(4, expires_in_seconds=1800))
    assert seen == {"max_participants": 4, "expires_in_seconds": 1800}
    assert info.session_id == "s1" and info.expires_at.hour == 12


def test_create_defaults_omit_fields():
    seen = {}

    def handler(req):
        seen.update(json.loads(req.content))
        return httpx.Response(201, json={"session_id": "s2"})

    assert run(handler, lambda s: s.create()) == "s2"
    assert seen == {}


def test_roster_extend_update_join():
    def handler(req):
        path, body = req.url.path, json.loads(req.content or b"null")
        if req.method == "POST" and path.endswith("/extend"):
            assert body == {"expires_in_seconds": 600}
            return httpx.Response(200, json={"session_id": "s1", "expires_at": "2026-12-14T13:00:00Z"})
        if req.method == "GET" and path.endswith("/participants"):
            assert dict(req.url.params) == {"role": "customer"}
            return httpx.Response(200, json={"participants": [
                {"connection_id": "c1", "participant_id": "p1", "role": "customer", "display_name": "Ada", "ssrc": 42, "transport": "trunk", "new_field": 1}]})
        if req.method == "PATCH":
            assert body == {"tags": []}
            return httpx.Response(200, json={"participants": [{"connection_id": "c1", "participant_id": "p1", "tags": []}]})
        if path.endswith("/join"):
            assert body == {"role": "supervisor", "display_name": "Asha", "tags": ["staff"]}
            return httpx.Response(200, json={"session_id": "s1", "participant_id": "p", "connection_id": "c", "ticket": "t",
                                             "node": {"id": "n", "address": "a"}, "ssrc": 7, "role": "supervisor"})
        return httpx.Response(404)

    async def flow(s):
        at = await s.extend("s1", 600)
        ps = await s.list_participants("s1", role="customer")
        up = await s.update_participant("s1", "p1", tags=[])
        j = await s.join("s1", role="supervisor", display_name="Asha", tags=["staff"])
        return at, ps, up, j

    at, ps, up, j = run(handler, flow)
    assert at.hour == 13
    assert ps[0].ssrc == 42 and ps[0].display_name == "Ada" and ps[0].transport == "trunk"
    assert up[0].tags == []
    assert j.ssrc == 7 and j.role == "supervisor"
