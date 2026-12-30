"""Declared audio routing: who hears whom in a session.

Decision order per (speaker, listener): never yourself; the join ticket's
can_publish/can_subscribe is a hard ceiling; self-routed listeners
(RECORDER, TRANSCRIBER) follow their own subscription instead of the rules;
then deny beats allow; then the policy default ("all" or "none").
"""
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

ROUTING_DEFAULT_ALL = "all"
ROUTING_DEFAULT_NONE = "none"
RULE_ALLOW = "allow"
RULE_DENY = "deny"


class Selector(BaseModel):
    """Matches participants; every set field must match, empty matches all."""
    model_config = ConfigDict(extra="ignore")
    roles: List[str] = []
    not_roles: List[str] = []
    participant_ids: List[str] = []
    not_participant_ids: List[str] = []
    kinds: List[str] = []
    tags_any: List[str] = []
    tags_all: List[str] = []
    not_tags: List[str] = []


class Rule(BaseModel):
    """allow/deny audio from matching speakers to matching listeners.
    Build with Rule(action=RULE_DENY, from_=Selector(...), to=Selector())."""
    model_config = ConfigDict(extra="ignore", populate_by_name=True)
    id: Optional[str] = None  # assigned by the control plane when empty
    # What the rule is about; empty means audio. Video has VideoRule.
    media: List[str] = []
    action: str  # "allow" | "deny"
    from_: Selector = Field(default_factory=Selector, alias="from")
    to: Selector = Field(default_factory=Selector)
    owner: Optional[str] = None
    ephemeral: bool = False

    def to_json(self) -> dict:
        out = {"action": self.action, "from": _sel(self.from_), "to": _sel(self.to)}
        if self.id:
            out["id"] = self.id
        if self.media:
            out["media"] = list(self.media)
        if self.owner:
            out["owner"] = self.owner
        if self.ephemeral:
            out["ephemeral"] = True
        return out


class VideoRule(BaseModel):
    """Lets viewers matching `to` see the video of participants matching
    `from_` (or denies it). Deny wins; without a matching allow nobody sees
    anything. kinds: ["screen"], empty means every kind."""
    model_config = ConfigDict(extra="ignore", populate_by_name=True)
    id: Optional[str] = None
    action: str = RULE_ALLOW
    kinds: List[str] = []
    from_: Selector = Field(default_factory=Selector, alias="from")
    to: Selector = Field(default_factory=Selector)

    def to_json(self) -> dict:
        out: dict = {"action": self.action, "from": _sel(self.from_), "to": _sel(self.to)}
        if self.id:
            out["id"] = self.id
        if self.kinds:
            out["kinds"] = list(self.kinds)
        return out


class JoinDefault(BaseModel):
    """Ephemeral rules for every newcomer matching `match`."""
    model_config = ConfigDict(extra="ignore")
    match: Selector = Selector()
    preset: Optional[str] = None  # only "listen_only"
    hears: Optional[Selector] = None
    heard_by: Optional[Selector] = None

    def to_json(self) -> dict:
        out: dict = {"match": _sel(self.match)}
        if self.preset:
            out["preset"] = self.preset
        if self.hears is not None:
            out["hears"] = _sel(self.hears)
        if self.heard_by is not None:
            out["heard_by"] = _sel(self.heard_by)
        return out


class RoutingPolicy(BaseModel):
    """A whole policy, for replace() or sessions.create(routing=...).
    video_rules: None keeps the stored ones, [] removes them all."""
    default: str = ROUTING_DEFAULT_ALL
    rules: List[Rule] = []
    join_defaults: List[JoinDefault] = []
    video_rules: Optional[List[VideoRule]] = None

    def to_json(self) -> dict:
        out: dict = {"default": self.default}
        if self.rules:
            out["rules"] = [r.to_json() for r in self.rules]
        if self.join_defaults:
            out["join_defaults"] = [d.to_json() for d in self.join_defaults]
        if self.video_rules is not None:
            out["video_rules"] = [r.to_json() for r in self.video_rules]
        return out


class Routing(BaseModel):
    """The stored policy; applied_version is what the bridge enforces."""
    model_config = ConfigDict(extra="ignore")
    session_id: str
    version: int = 0
    default: str = ROUTING_DEFAULT_ALL
    rules: List[Rule] = []
    join_defaults: List[JoinDefault] = []
    video_rules: List[VideoRule] = []
    applied_version: int = 0


class RoutingResult(BaseModel):
    """Reply to a routing write. applied: the bridge already enforces
    version (only waited for when asked; False means still pending)."""
    model_config = ConfigDict(extra="ignore")
    session_id: str
    version: int = 0
    applied: bool = False
    applied_version: int = 0
    rule_ids: List[str] = []


class EffectiveRouting(BaseModel):
    """Who a connection hears and is heard by right now (participant ids)."""
    model_config = ConfigDict(extra="ignore")
    hears: List[str] = []
    heard_by: List[str] = []


class JoinRouting(BaseModel):
    """Join-scoped ephemeral routing for one participant."""
    preset: Optional[str] = None  # "listen_only"
    hears: Optional[Selector] = None
    heard_by: Optional[Selector] = None

    def to_json(self) -> dict:
        out: dict = {}
        if self.preset:
            out["preset"] = self.preset
        if self.hears is not None:
            out["hears"] = _sel(self.hears)
        if self.heard_by is not None:
            out["heard_by"] = _sel(self.heard_by)
        return out


def _sel(s: Selector) -> dict:
    return s.model_dump(exclude_defaults=True)
