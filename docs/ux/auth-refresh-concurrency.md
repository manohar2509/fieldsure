# Concurrent refresh rotation, 4 Dec 2026

Refresh-token consumption now locks the selected refresh-session row before
checking eligibility and creating a successor. Concurrent requests using one
cookie serialize. After the winning request commits, the waiting request
rechecks the unrevoked predicate and cannot create a second successor.

The real-Postgres test holds the first successful rotation transaction open,
starts a competing rotation, proves that it blocks, then commits the first and
checks that the competitor is rejected. Exactly one live successor remains.
This changes no schema, cookie shape or API contract. It does not introduce
refresh-token families or promise cross-tab automatic recovery after a rejected
rotation; client coordination is handled separately.

The enterprise-auth module is explicitly marked `integrity`, keeping these real
Postgres checks out of `make test` and inside the integrity suite.
