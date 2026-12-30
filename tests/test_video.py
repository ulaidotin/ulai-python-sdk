import json

import httpx
import pytest

from test_routing import run
from ulai_api import Routing, RoutingPolicy, Selector, VideoRule, is_routing_unsupported, is_video_unavailable


def test_requests():
    bodies = []

    def handler(req):
        bodies.append(json.loads(req.content))
        return httpx.Response(200, json={
            "session_id": "s1", "participant_id": "ana", "connection_id": "c", "ticket": "t",
            "node": {"id": "n", "address": "a"},
            "participants": [{"connection_id": "c", "participant_id": "ana", "can_publish_screen": True}]})

    async def go(r, s):
        await s.create()
        await s.create(visible_to="all", max_videos=2)
        await s.create(video=True)
        await s.join("s1", can_publish_screen=True)
        await s.join("s1", may_publish_screen=True)
        await r.replace("s1", RoutingPolicy())
        await r.replace("s1", RoutingPolicy(video_rules=[]))
        await r.replace("s1", RoutingPolicy(video_rules=[VideoRule(from_=Selector(participant_ids=["ana"]))]))
        return await s.update_participant("s1", "ana", can_publish_screen=True)

    people = run(handler, go)
    assert people[0].can_publish_screen
    assert bodies == [
        {}, {"video": {"visible_to": "all", "max_videos": 2}}, {"video": {}},
        {"can_publish_screen": True}, {"may_publish_screen": True},
        {"default": "all"},  # keeps the stored video rules
        {"default": "all", "video_rules": []},
        {"default": "all", "video_rules": [{"action": "allow", "from": {"participant_ids": ["ana"]}, "to": {}}]},
        {"can_publish_screen": True},
    ]


def test_policy_round_trip():
    """Reading a policy and writing it back changes nothing, media included."""
    stored = {"default": "none",
              "rules": [{"id": "a", "media": ["audio"], "action": "allow", "from": {}, "to": {}}],
              "video_rules": [{"id": "v", "action": "allow", "kinds": ["screen"], "from": {}, "to": {}}]}
    got = Routing(session_id="s1", **stored)
    assert RoutingPolicy(default=got.default, rules=got.rules, video_rules=got.video_rules).to_json() == stored


@pytest.mark.parametrize("status,text,want", [
    (409, "video_unsupported: x", True), (503, "video_unavailable: x", True),
    (409, "routing_unsupported: x", False), (503, "no nodes", False)])
def test_errors(status, text, want):
    with pytest.raises(httpx.HTTPStatusError) as e:
        run(lambda req: httpx.Response(status, text=text), lambda r, s: s.create(video=True))
    assert is_video_unavailable(e.value) is want
    assert not want or not is_routing_unsupported(e.value)
