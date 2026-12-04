# Language preference transaction, 4 Dec 2026

A changed language is an atomic session boundary. Core validates the language,
takes the same per-user advisory lock as session creation, closes active live
sessions and every unaccepted confirmation window, and only then writes the user
and technician profile language. Closing live rows takes the exclusive lock that
waits for already-fenced commits. Session creation cannot interleave with these
changes. The same rule applies to an Ops language edit. Phone-only and unchanged
language saves preserve an active session.

If a commit already holds its shared session lock, it completes first and its
receipt remains recoverable. If the preference save wins, old voice calls return
STALE_SESSION and old tap confirmations find no open confirmation window. The
next session reads the saved language and requires a fresh read-back and playback;
an old nonce is never rearmed or translated. Window-close SSE uses the existing
protocol with reason `language_changed`; no frozen message changed.

Web must end old capture/playback and open a fresh socket hello after a successful
changed-language save. An old socket may not renew a session that Core closed.
Changing a stopped session's language does not start voice.

Real-Postgres tests exercise both actual race orders for voice and tap, verify a
single operation/outbox and recoverable receipt when commit wins, reject the old
window when the preference wins, preserve no-op/phone updates, cover Ops edits,
and verify a new Telugu read-back uses a new unarmed nonce.
