import httpx
from typing import Any, Dict, List, Optional, Sequence, Union

from ..models.routing import Routing, RoutingPolicy, RoutingResult, Rule, Selector, _sel


class RoutingService:
    """Declared audio routing for a session (project key or system secret).

    Every write bumps the policy version. Pass if_match=<version> to fail
    with HTTP 412 if someone changed it since you read it, and
    wait_applied=True to return only once the bridge enforces it (~2 s cap).
    Presets listen_only, whisper and isolate wait by default.
    """

    def __init__(self, client: httpx.AsyncClient):
        self._client = client

    async def get(self, session_id: str) -> Routing:
        resp = await self._client.get(f"/api/v1/sessions/{session_id}/routing")
        resp.raise_for_status()
        return Routing(**resp.json())

    async def replace(self, session_id: str, policy: RoutingPolicy, *,
                      if_match: Optional[int] = None, wait_applied: Optional[bool] = None) -> RoutingResult:
        return await self._write("PUT", f"/api/v1/sessions/{session_id}/routing", policy.to_json(), if_match, wait_applied)

    async def add_rules(self, session_id: str, rules: Sequence[Rule], *,
                        if_match: Optional[int] = None, wait_applied: Optional[bool] = None) -> RoutingResult:
        body = {"rules": [r.to_json() for r in rules]}
        return await self._write("POST", f"/api/v1/sessions/{session_id}/routing/rules", body, if_match, wait_applied)

    async def remove_rule(self, session_id: str, rule_id: str, *,
                          if_match: Optional[int] = None, wait_applied: Optional[bool] = None) -> RoutingResult:
        return await self._write("DELETE", f"/api/v1/sessions/{session_id}/routing/rules/{rule_id}", None, if_match, wait_applied)

    async def listen_only(self, session_id: str, participant_id: str, **kw) -> RoutingResult:
        """Nobody hears participant_id; it still hears everyone."""
        return await self._preset(session_id, "listen_only", {"participant_id": participant_id}, **kw)

    async def whisper(self, session_id: str, from_ids: Sequence[str], to_ids: Sequence[str], **kw) -> RoutingResult:
        """from_ids are heard only by to_ids (e.g. supervisor coaching an agent)."""
        return await self._preset(session_id, "whisper", {"from": list(from_ids), "to": list(to_ids)}, **kw)

    async def barge(self, session_id: str, participant_id: str, **kw) -> RoutingResult:
        """Removes listen_only/whisper/isolate on participant_id: everyone hears it."""
        return await self._preset(session_id, "barge", {"participant_id": participant_id}, **kw)

    async def isolate(self, session_id: str, participant_id: str,
                      hears: Union[None, Selector, Sequence[str]] = None, **kw) -> RoutingResult:
        """participant_id hears only `hears` (participant ids or a Selector); None = nobody."""
        body: Dict[str, Any] = {"participant_id": participant_id}
        if isinstance(hears, Selector):
            body["hears"] = _sel(hears)
        elif hears:
            body["hears"] = list(hears)
        return await self._preset(session_id, "isolate", body, **kw)

    async def group(self, session_id: str, name: str, members: Sequence[str], **kw) -> RoutingResult:
        """Tags members group:<name> and lets them hear each other (use with default "none")."""
        return await self._preset(session_id, "group", {"name": name, "members": list(members)}, **kw)

    async def update_subscription(self, session_id: str, participant_id: str, subscription: Selector, *,
                                  if_match: Optional[int] = None, wait_applied: Optional[bool] = None) -> RoutingResult:
        """What a self-routed RECORDER/TRANSCRIBER hears. Needs the system secret."""
        return await self._write("PUT", f"/api/v1/sessions/{session_id}/participants/{participant_id}/subscription",
                                 _sel(subscription), if_match, wait_applied)

    async def _preset(self, session_id: str, name: str, body: Dict[str, Any], *,
                      if_match: Optional[int] = None, wait_applied: Optional[bool] = None) -> RoutingResult:
        return await self._write("POST", f"/api/v1/sessions/{session_id}/routing/presets/{name}", body, if_match, wait_applied)

    async def _write(self, method: str, path: str, body: Optional[Dict[str, Any]],
                     if_match: Optional[int], wait_applied: Optional[bool]) -> RoutingResult:
        headers = {"If-Match": f'"{if_match}"'} if if_match is not None else None
        params = None
        if wait_applied is not None:
            params = {"wait": "applied" if wait_applied else "false"}
        resp = await self._client.request(method, path, json=body, headers=headers, params=params)
        resp.raise_for_status()
        return RoutingResult(**resp.json())


def is_version_conflict(err: BaseException) -> bool:
    """True for the 412 an if_match write gets when the policy moved on."""
    return isinstance(err, httpx.HTTPStatusError) and err.response.status_code == 412


def is_video_unavailable(err: BaseException) -> bool:
    """True when no bridge with video is free, or the session's own bridge
    doesn't have it."""
    if not isinstance(err, httpx.HTTPStatusError):
        return False
    r = err.response
    return (r.status_code == 409 and "video_unsupported" in r.text
            or r.status_code == 503 and "video_unavailable" in r.text)


def is_routing_unsupported(err: BaseException) -> bool:
    """True when the session's bridge node doesn't support routing yet."""
    return (isinstance(err, httpx.HTTPStatusError) and err.response.status_code == 409
            and "routing_unsupported" in err.response.text)
