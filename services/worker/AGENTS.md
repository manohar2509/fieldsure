# Worker rules

- ERP work goes through the adapter interface in `erp/base.py` (frozen) and only from outbox rows. Look up by `fieldsure_event_id` before creating anything.
- All Google SDK calls live in `platform/gcp/` behind an interface with a fake for tests. Unit tests use `httpx.MockTransport`, never a real ERPNext.
- Never run the scripts in `infra/gcp/` or any command that creates or changes a cloud resource without the owner. Say what it costs first.
