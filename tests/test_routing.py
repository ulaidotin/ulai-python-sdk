import asyncio
import json

import httpx
import pytest

from ulai_api import Rule, RoutingPolicy, Selector, is_routing_unsupported, is_version_conflict
from ulai_api.services.routing import RoutingService
from ulai_api.services.sessions import SessionService


def run(handler, fn):
    async def main():
        async with httpx.AsyncClient(base_url="http://cp", transport=httpx.MockTransport(handler)) as c:
            return await fn(RoutingService(c), SessionService(c))
    return asyncio.run(main())


def test_whisper_preset_request():
    seen = {}

    def handler(req):
        seen.update(method=req.method, path=req.url.path, query=dict(req.url.params),
                    if_match=req.headers.get("if-match"), body=json.loads(req.content))
        return httpx.Response(200, json={"session_id": "s1", "version": 5, "applied": True,
                                         "applied_version": 5, "rule_ids": ["r_a", "r_b"]})

    res = run(handler, lambda r, s: r.whisper("s1", ["sup-1"], ["agent-1"], if_match=4, wait_applied=True))
    assert seen == {"method": "POST", "path": "/api/v1/sessions/s1/routing/presets/whisper",
                    "query": {"wait": "applied"}, "if_match": '"4"',
                    "body": {"from": ["sup-1"], "to": ["agent-1"]}}
    assert res.version == 5 and res.applied and res.rule_ids == ["r_a", "r_b"]


def test_replace_add_remove_get():
    calls = []

    def handler(req):
        calls.append((req.method, req.url.path, req.content and json.loads(req.content)))
        if req.method == "GET":
            return httpx.Response(200, json={"session_id": "s1", "version": 3, "default": "all",
                                             "rules": [{"id": "r_1", "action": "deny", "from": {"roles": ["supervisor"]}, "to": {}}],
                                             "applied_version": 3})
        return httpx.Response(200, json={"session_id": "s1", "version": 2})

    deny = Rule(action="deny", from_=Selector(roles=["supervisor"]))

    async def go(r, s):
        await r.replace("s1", RoutingPolicy(rules=[deny]))
        await r.add_rules("s1", [deny])
        await r.remove_rule("s1", "r_x")
        return await r.get("s1")

    got = run(handler, go)
    rule_json = {"action": "deny", "from": {"roles": ["supervisor"]}, "to": {}}
    assert calls[0] == ("PUT", "/api/v1/sessions/s1/routing", {"default": "all", "rules": [rule_json]})
    assert calls[1] == ("POST", "/api/v1/sessions/s1/routing/rules", {"rules": [rule_json]})
    assert calls[2][:2] == ("DELETE", "/api/v1/sessions/s1/routing/rules/r_x")
    assert got.rules[0].from_.roles == ["supervisor"] and got.applied_version == 3


def test_errors():
    def handler(req):
        if req.url.path.endswith("barge"):
            return httpx.Response(412, text="routing version mismatch")
        return httpx.Response(409, text="routing_unsupported: assigned node does not support routing/v1")

    with pytest.raises(httpx.HTTPStatusError) as e:
        run(handler, lambda r, s: r.barge("s1", "sup-1", if_match=1))
    assert is_version_conflict(e.value) and not is_routing_unsupported(e.value)
    with pytest.raises(httpx.HTTPStatusError) as e:
        run(handler, lambda r, s: r.get("s1"))
    assert is_routing_unsupported(e.value)


def test_session_routing_fields():
    bodies = []

    def handler(req):
        if req.method == "GET":
            assert req.url.params["include"] == "routing"
            return httpx.Response(200, json={"participants": [{"connection_id": "c", "participant_id": "sup-1",
                                                               "effective": {"hears": ["cust-1"], "heard_by": []}}]})
        bodies.append(json.loads(req.content))
        if req.url.path == "/api/v1/sessions":
            return httpx.Response(201, json={"session_id": "s1"})
        if req.method == "PATCH":
            return httpx.Response(200, json={"participants": []})
        return httpx.Response(200, json={"session_id": "s1", "participant_id": "p", "connection_id": "c",
                                         "ticket": "t", "node": {"id": "n", "address": "a"}})

    async def go(r, s):
        await s.create(4, expires_in_seconds=60, routing=RoutingPolicy(default="none"))
        await s.join("s1", listen_only=True, subscription=Selector(roles=["customer"]))
        await s.update_participant("s1", "cust-1", can_publish=False)
        return await s.list_participants("s1", include_routing=True)

    people = run(handler, go)
    assert bodies[0]["routing"] == {"default": "none"}
    assert bodies[1]["routing"] == {"preset": "listen_only"} and bodies[1]["subscription"] == {"roles": ["customer"]}
    assert bodies[2] == {"can_publish": False}
    assert people[0].effective.hears == ["cust-1"]
