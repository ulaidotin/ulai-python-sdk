# Ulai Python SDK

Python server SDK for Ulai Cloud telephony and session management.

Agents (putting one in a room, following a call, answering tools) are in their own SDK,
[ulai-agents](https://github.com/ulaidotin/agent-sdk-python).
## Sessions

```python
# Say how long the session may run; at the deadline the control plane ends it
# for everyone (reason "expired"). extend() pushes the deadline out.
info = await client.sessions.create_info(max_participants=4, expires_in_seconds=1800)

join = await client.sessions.join(info.session_id, role="customer", display_name="Ada")

# Who's in the call: role, display name and the SSRC their audio carries.
for p in await client.sessions.list_participants(info.session_id):
    print(p.ssrc, p.role, p.display_name, p.transport)
```

## Video: screen sharing

Optional, and off unless you ask for it. The simple case, where everyone sees
every shared screen:

```python
sid = await client.sessions.create(expires_in_seconds=3600, visible_to="all")
join = await client.sessions.join(sid, can_publish_screen=True)
```

- Control who sees whom with `RoutingPolicy(video_rules=[VideoRule(...)])`.
  `None` keeps the stored rules, `[]` removes them.
- `may_publish_screen=True` allows it for later: turn it on and off with
  `update_participant(..., can_publish_screen=...)`. Muting someone doesn't stop
  their share.
- `is_video_unavailable(err)`: no bridge with video.

## Audio routing: who hears whom

By default everyone in a session hears everyone. A server-side caller
(project API key or system secret) can change that during the call; the
bridge enforces it per audio path.

```python
from ulai_api import Rule, RoutingPolicy, Selector, is_version_conflict

sid = info.session_id
# A supervisor joins silently: hears everyone, nobody hears them.
sup = await client.sessions.join(sid, role="supervisor", listen_only=True)

# Coach the agent without the customer hearing (waits until the bridge applies it).
await client.routing.whisper(sid, [sup.participant_id], ["agent-1"])
# Take over: everyone hears the supervisor again.
await client.routing.barge(sid, sup.participant_id)

# Server mute / deafen (can't exceed the join ticket).
await client.sessions.update_participant(sid, "cust-1", can_publish=False)

# Who hears whom right now.
for p in await client.sessions.list_participants(sid, include_routing=True):
    print(p.participant_id, p.effective.hears, p.effective.heard_by)

# Raw rules: deny beats allow; default "none" silences everyone unless allowed.
cur = await client.routing.get(sid)
await client.routing.add_rules(sid, [Rule(action="deny", from_=Selector(roles=["bot"]), to=Selector(roles=["customer"]))],
                               if_match=cur.version)  # 412 (is_version_conflict) if it changed meanwhile
```

- Presets: `listen_only`, `whisper`, `barge`, `isolate(pid, hears=None)`, `group(name, members)`.
- Policy: `get`, `replace(RoutingPolicy(default, rules, join_defaults))`, `add_rules`, `remove_rule`;
  initial policy via `sessions.create(..., routing=RoutingPolicy(...))`.
- Recorders/transcribers (RECORDER/TRANSCRIBER kinds) ignore the rules and pick their own audio:
  `sessions.join(..., subscription=Selector(...))`, later `routing.update_subscription` (system secret).
- `wait_applied=True` returns once the bridge enforces the change (~2 s cap; `applied=False` means still pending).
  `is_routing_unsupported(err)`: the session's bridge is too old.
