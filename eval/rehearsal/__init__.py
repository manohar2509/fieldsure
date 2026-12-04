"""Rerunnable rehearsal of the 90 second demo against a deployed FieldSure (web URL).

It plays the technician with synthetic speech over the real voice route, and the manager and Ops
through the REST routes. See `docs/demo-checklist.md` and the runbook section "Demo rehearsal on
staging". Real Gemini runs are counted and capped in `budget.py`.
"""
