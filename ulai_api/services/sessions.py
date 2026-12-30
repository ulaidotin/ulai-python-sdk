import httpx
from typing import Any, Dict, List, Optional
from ..models.sessions import Session, SessionInfo, JoinInfo, Participant, ParticipantKind, SIPDirection
from ..models.routing import JoinRouting, RoutingPolicy, Selector, _sel

_UNSET: Any = object()

class SessionService:
    def __init__(self, client: httpx.AsyncClient):
        self._client = client

    async def create(
        self,
        max_participants: Optional[int] = None,
        metadata: Optional[Dict[str, str]] = None,
        expires_in_seconds: Optional[int] = None,
        routing: Optional[RoutingPolicy] = None,
        video: bool = False,
        visible_to: Optional[str] = None,
        max_videos: Optional[int] = None,
    ) -> str:
        """Provisions a new room and returns its session ID.

        expires_in_seconds: how long the session may run (30 s up to the
        control plane's maximum, 4 h by default). At the deadline the control
        plane ends it for everyone with reason "expired"; extend() pushes it
        out. The control plane will soon require it.
        max_participants: None means the control plane's default (10).
        routing: initial audio routing policy (see RoutingService).
        video: place it on a bridge that can carry video (screen sharing).
        visible_to: "all" lets everyone see everyone's video; otherwise nobody
        does until routing.video_rules say so. Implies video.
        max_videos: how many may be live at once. Implies video.
        """
        return (await self.create_info(max_participants, metadata, expires_in_seconds, routing,
                                       video, visible_to, max_videos)).session_id

    async def create_info(
        self,
        max_participants: Optional[int] = None,
        metadata: Optional[Dict[str, str]] = None,
        expires_in_seconds: Optional[int] = None,
        routing: Optional[RoutingPolicy] = None,
        video: bool = False,
        visible_to: Optional[str] = None,
        max_videos: Optional[int] = None,
    ) -> SessionInfo:
        """Like create(), also returning the deadline and size."""
        payload: Dict[str, Any] = {}
        if max_participants is not None:
            payload["max_participants"] = max_participants
        if expires_in_seconds is not None:
            payload["expires_in_seconds"] = int(expires_in_seconds)
        if metadata:
            payload["metadata"] = metadata
        if routing is not None:
            payload["routing"] = routing.to_json()
        if video or visible_to or max_videos:
            payload["video"] = {k: v for k, v in {"visible_to": visible_to, "max_videos": max_videos}.items() if v}

        resp = await self._client.post("/api/v1/sessions", json=payload)
        resp.raise_for_status()
        return SessionInfo(**resp.json())

    async def extend(self, session_id: str, expires_in_seconds: int):
        """Moves a live session's deadline to now + expires_in_seconds (later
        only, never past the maximum duration from creation). Returns the new
        deadline."""
        resp = await self._client.post(
            f"/api/v1/sessions/{session_id}/extend",
            json={"expires_in_seconds": int(expires_in_seconds)},
        )
        resp.raise_for_status()
        return SessionInfo(**resp.json()).expires_at

    async def list_participants(
        self,
        session_id: str,
        role: Optional[str] = None,
        kind: Optional[str] = None,
        status: Optional[str] = None,
        participant_id: Optional[str] = None,
        include_routing: bool = False,
    ) -> List[Participant]:
        """Returns the session's connections (oldest join first) with role,
        display name and SSRC, e.g. for a recorder to label what it hears.
        include_routing fills Participant.effective (who hears whom now)."""
        params = {k: v for k, v in {
            "role": role, "kind": kind, "status": status, "participant_id": participant_id,
            "include": "routing" if include_routing else None,
        }.items() if v}
        resp = await self._client.get(f"/api/v1/sessions/{session_id}/participants", params=params)
        resp.raise_for_status()
        return [Participant(**p) for p in resp.json().get("participants") or []]

    async def update_participant(
        self,
        session_id: str,
        participant_id: str,
        role: Optional[str] = _UNSET,
        display_name: Optional[str] = _UNSET,
        tags: Optional[List[str]] = _UNSET,
        can_publish: Optional[bool] = None,
        can_subscribe: Optional[bool] = None,
        can_publish_screen: Optional[bool] = None,
    ) -> List[Participant]:
        """Changes a participant's labels (every connection of it); omitted
        arguments are left as they are. can_publish=False is a server mute,
        can_subscribe=False a server deafen, can_publish_screen allows or
        stops screen sharing (a mute doesn't); none can exceed the join
        ticket."""
        payload: Dict[str, Any] = {}
        if role is not _UNSET:
            payload["role"] = role or ""
        if display_name is not _UNSET:
            payload["display_name"] = display_name or ""
        if tags is not _UNSET:
            payload["tags"] = list(tags or [])
        if can_publish is not None:
            payload["can_publish"] = can_publish
        if can_subscribe is not None:
            payload["can_subscribe"] = can_subscribe
        if can_publish_screen is not None:
            payload["can_publish_screen"] = can_publish_screen
        resp = await self._client.patch(
            f"/api/v1/sessions/{session_id}/participants/{participant_id}", json=payload,
        )
        resp.raise_for_status()
        return [Participant(**p) for p in resp.json().get("participants") or []]

    async def get(self, session_id: str) -> Session:
        """Fetches the current state of a session."""
        resp = await self._client.get(f"/api/v1/sessions/{session_id}")
        resp.raise_for_status()
        return Session(**resp.json())

    async def join(
        self, 
        session_id: str, 
        participant_id: str = "", 
        kind: Optional[ParticipantKind] = None,
        sub_kind: Optional[str] = None,
        sip_direction: Optional[SIPDirection] = None,
        can_publish: Optional[bool] = None,
        can_subscribe: Optional[bool] = None,
        metadata: Optional[Dict[str, str]] = None,
        role: Optional[str] = None,
        display_name: Optional[str] = None,
        tags: Optional[List[str]] = None,
        listen_only: bool = False,
        routing: Optional[JoinRouting] = None,
        subscription: Optional[Selector] = None,
        can_publish_screen: bool = False,
        may_publish_screen: bool = False,
    ) -> JoinInfo:
        """Joins an existing session and returns connection tickets.

        listen_only: join silently (hears everyone, nobody hears it), from
        the first frame; shorthand for routing=JoinRouting(preset="listen_only").
        routing: join-scoped ephemeral rules, removed when it leaves.
        subscription: what a self-routed RECORDER/TRANSCRIBER hears (system secret).
        can_publish_screen: may share a screen from the start.
        may_publish_screen: not yet, but update_participant can allow it later.
        """
        
        # SIP EXCLUSIVITY LOGIC
        if kind == ParticipantKind.SIP and not sip_direction:
            raise ValueError("sip_direction is strictly required when kind is SIP")
        if kind != ParticipantKind.SIP and sip_direction:
            raise ValueError("sip_direction can only be provided when kind is SIP")

        payload = {}
        if participant_id:
            payload["participant_id"] = participant_id
        if kind is not None:
            payload["kind"] = kind.value
        if sub_kind is not None:
            payload["sub_kind"] = sub_kind
        if sip_direction is not None:
            payload["sip_direction"] = sip_direction.value
        if can_publish is not None:
            payload["can_publish"] = can_publish
        if can_subscribe is not None:
            payload["can_subscribe"] = can_subscribe
        if metadata:
            payload["metadata"] = metadata
        if role:
            payload["role"] = role
        if display_name:
            payload["display_name"] = display_name
        if tags:
            payload["tags"] = list(tags)
        if listen_only and routing is None:
            routing = JoinRouting(preset="listen_only")
        if routing is not None:
            payload["routing"] = routing.to_json()
        if subscription is not None:
            payload["subscription"] = _sel(subscription)
        if can_publish_screen:
            payload["can_publish_screen"] = True
        if may_publish_screen:
            payload["may_publish_screen"] = True

        resp = await self._client.post(f"/api/v1/sessions/{session_id}/join", json=payload)
        resp.raise_for_status()
        return JoinInfo(**resp.json())

    async def terminate(self, session_id: str) -> None:
        """Authoritatively ends a session for all participants."""
        resp = await self._client.delete(f"/api/v1/sessions/{session_id}")
        resp.raise_for_status()

    async def watch(self, session_id: str) -> str:
        """Mints an events token for a pure observer."""
        resp = await self._client.post(f"/api/v1/sessions/{session_id}/watch")
        resp.raise_for_status()
        return resp.json()["events_token"]