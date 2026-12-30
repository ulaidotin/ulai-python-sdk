from datetime import datetime
from typing import Dict, List, Optional
from pydantic import BaseModel, ConfigDict
from enum import Enum
from .routing import EffectiveRouting, Selector


class ParticipantKind(str, Enum):
    STANDARD = "STANDARD"
    AGENT = "AGENT"
    SIP = "SIP"
    TRANSCRIBER = "TRANSCRIBER"
    RECORDER = "RECORDER"

class SIPDirection(str, Enum):
    INBOUND = "INBOUND"
    OUTBOUND = "OUTBOUND"

class NodeInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    address: str


class JoinInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    session_id: str
    participant_id: str
    connection_id: str
    ticket: str
    node: NodeInfo
    webrtc_url: Optional[str] = None
    ws_url: Optional[str] = None
    wt_url: Optional[str] = None
    events_token: Optional[str] = None
    # SSRC of this connection's audio on the bridge; the resolved role.
    ssrc: int = 0
    role: Optional[str] = None


class Session(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    assigned_node: str
    assigned_node_id: str
    status: str
    created_at: datetime
    expires_at: datetime
    max_participants: int
    participant_count: int
    metadata: Optional[Dict[str, str]] = None


class SessionInfo(BaseModel):
    """What the control plane returns for a new session."""
    model_config = ConfigDict(from_attributes=True)
    session_id: str
    expires_at: Optional[datetime] = None
    max_participants: Optional[int] = None


class Participant(BaseModel):
    """One connection in a session's roster."""
    model_config = ConfigDict(from_attributes=True, extra="ignore")
    connection_id: str
    participant_id: str
    status: Optional[str] = None  # pending | connected
    origin: Optional[str] = None
    kind: Optional[str] = None
    sub_kind: Optional[str] = None
    sip_direction: Optional[str] = None
    can_publish: bool = False
    can_subscribe: bool = False
    can_publish_screen: bool = False  # may share a screen now
    joined_at: Optional[datetime] = None
    connected_at: Optional[datetime] = None
    metadata: Optional[Dict[str, str]] = None
    role: Optional[str] = None
    display_name: Optional[str] = None
    tags: List[str] = []
    # Identifies this connection's audio on the bridge (4-byte big-endian
    # prefix on WS/WT/trunk frames).
    ssrc: int = 0
    transport: Optional[str] = None  # webrtc | ws | wt | trunk
    # Self-routed listeners (RECORDER/TRANSCRIBER) hear what subscription
    # selects instead of following the session's routing rules.
    self_routed: bool = False
    subscription: Optional[Selector] = None
    # Who it hears / is heard by now; only with include_routing=True.
    effective: Optional[EffectiveRouting] = None
