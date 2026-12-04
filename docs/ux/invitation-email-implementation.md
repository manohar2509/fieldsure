# Invitation email implementation, 4 Dec 2026

Core implements the invitation portion of CR19. Account creation commits before
SMTP and reports `invite_email_status`: disabled, accepted, failed or unknown.
The retained `invite_email_sent` field means SMTP acceptance, never confirmed inbox
delivery. Invalid SMTP configuration fails closed and reports failed rather than
exposing credentials or SMTP server replies. With no SMTP host, sending is disabled.

SMTP requires username, password, sender and an explicit public app origin. Port
587 uses certificate-verified STARTTLS; 465 uses certificate-verified implicit TLS.
Passwords are preserved exactly. Links allow HTTPS origins, with HTTP only for
loopback local development; Cloud Run rejects loopback links. Both transport
operations use bounded ten-second socket timeouts. A lost connection during DATA
is unknown; explicit authentication/recipient rejection is failed. A failure on
QUIT preserves an already known SMTP acceptance or rejection.

Ops can POST `/v1/admin/users/{user_id}/resend-invite` only while the account is
invited. Unknown accounts return 404, active/disabled accounts 409, other roles
403 and a repeated attempt within 60 seconds 429 with Retry-After. This reuses
the existing account; it never creates identities or activates a user.

The existing user row lock serializes a cooldown reservation in the audit log,
which is committed before SMTP. Creation reserves the same cooldown. Concurrent
requests see the durable reservation after waiting for the row lock. No schema
change and no notification queue were introduced. A process failure after a
reservation may leave no result audit; a failure after SMTP acceptance may cause
a duplicate on a later manual retry. Exactly-once mail is not promised. A result
audit failure is logged safely without hiding the already-created account.

Validation: fake SMTP tests cover TLS, SSL, invalid config/links, auth and recipient
rejection, timeout, header injection and sanitized logging. Ten real-Postgres
enterprise-auth tests cover existing auth, invite outcomes, safe manual retry,
role/status guards, identity preservation, durable concurrent cooldown and a
result-audit failure. No live email or cloud change was performed. The integration
owner records final whole-suite results after combining the API documentation.
