# What Buddy can observe

Buddy's bridge reads the configured shared Codex App Server on the computer. The project exercised the Linux Unix-socket interface with App Server 0.171.0 and inspected CLI 0.172.0 for the distinction between approvals and user-input requests. Other client versions can expose different events.

| Session source | What the face can show |
| --- | --- |
| Loaded chat on the configured server | Runtime working or waiting flags, including question and approval flags where available. A completed latest turn can produce the completed face. |
| CLI session opened with `buddy codex -- --no-alt-screen` | The same runtime status, plus observed pending request IDs and activity phases such as thinking, using tools, or replying. |
| Independent server or unloaded history | Live monitoring requires access to the server that owns the session. Archived and unloaded chats do not count as open dots. |

The observer groups internal subagents with their parent chat. Input requests take priority across pages. Users answer and approve in their Codex client. The relay forwards the normal CLI traffic and derives display metadata from event types and IDs. The device receives counts, anonymized session slots, status, and display timing.

The allowance ring uses the overall weekly window returned by `account/rateLimits/read`. Expired, missing, or unavailable data produces a dashed ring. Session dots continue to show their own state.

The client-side “Implement this plan?” picker was outside the observed request protocol in CLI 0.172.0. While that picker is open the display can still show the preceding completed turn.
