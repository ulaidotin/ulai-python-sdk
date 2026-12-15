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
