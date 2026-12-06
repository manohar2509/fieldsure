"""S1d: rules and wording over a draft whose part is split across sources."""
from services.core.domain import readback
from services.core.domain.contracts import DraftBody, DraftLine, RuleId, canonical_hash
from services.core.domain.results import PartInfo
from services.core.domain.rules.evaluate import Snapshot, evaluate

SOURCES = {"V-17": "van", "DEPOT-A": "depot", "PROCUREMENT": "procurement"}


def line(wh, qty, **kw):
    return DraftLine(part_id="PT-01", qty=qty, warehouse_id=wh, coverage="excluded",
                     rate_paise=1000, amount_paise=qty * 1000, **kw)


def snap(stock=None, **kw):
    base = {"limits": {"PT-01": (1, 8)}, "fitted": {"PT-01"},
                "stock": stock if stock is not None else {("V-17", "PT-01"): 2,
                                                       ("DEPOT-A", "PT-01"): 3},
                "sources": SOURCES, "tech_cap_paise": 10**9, "client_cap_paise": 10**9}
    base.update(kw)
    return Snapshot(**base)


def body(*lines):
    return DraftBody(work_order_id="WO-1", lines=list(lines))


def rules(findings, rule, severity=None):
    return [f for f in findings if f.rule == rule and (severity is None or f.severity == severity)]


def test_each_portion_is_checked_against_its_own_source():
    ok = evaluate(body(line("V-17", 2), line("DEPOT-A", 3), line("PROCUREMENT", 1)), snap())
    assert not rules(ok, RuleId.R07, "block")


def test_a_portion_larger_than_its_source_blocks():
    bad = evaluate(body(line("V-17", 3), line("PROCUREMENT", 1)), snap())
    assert len(rules(bad, RuleId.R07, "block")) == 1


def test_quantity_bounds_apply_to_the_total_not_to_each_portion():
    fine = evaluate(body(line("V-17", 2), line("DEPOT-A", 3), line("PROCUREMENT", 3)), snap())
    assert not rules(fine, RuleId.R03)
    over = evaluate(body(line("V-17", 2), line("DEPOT-A", 3), line("PROCUREMENT", 4)), snap())
    assert len(rules(over, RuleId.R03)) == 1


def test_coverage_and_repeat_repair_are_said_once_for_a_split_part():
    history = {"PT-01": [("WO-0", 19)]}
    found = evaluate(body(line("V-17", 2), line("DEPOT-A", 3)), snap(history=history))
    assert len(rules(found, RuleId.R06, "warn")) == 1
    assert len(rules(found, RuleId.R04)) == 1


def test_repeat_repair_still_warns_for_a_single_source_part():
    found = evaluate(body(line("V-17", 2)), snap(history={"PT-01": [("WO-0", 19)]}))
    assert len(rules(found, RuleId.R06, "warn")) == 1


def test_caps_add_up_over_all_portions():
    capped = evaluate(body(line("V-17", 2), line("DEPOT-A", 3)),
                      snap(tech_cap_paise=4000, client_cap_paise=4000))
    assert rules(capped, RuleId.R08, "warn") and rules(capped, RuleId.R09, "block")
    inside = evaluate(body(line("V-17", 2), line("DEPOT-A", 3)),
                      snap(tech_cap_paise=5000, client_cap_paise=5000))
    assert not rules(inside, RuleId.R08) and not rules(inside, RuleId.R09)


def test_only_the_portion_to_order_counts_for_the_procurement_limit():
    costs = {"part_cost_paise": {"PT-01": 1000}, "procurement_limit_paise": 1500}
    one = evaluate(body(line("V-17", 2), line("PROCUREMENT", 1)), snap(**costs))
    assert not rules(one, RuleId.R12, "warn") and rules(one, RuleId.R12, "info")
    two = evaluate(body(line("V-17", 2), line("PROCUREMENT", 2)), snap(**costs))
    assert rules(two, RuleId.R12, "warn")


def test_the_hash_binds_every_portion_and_ignores_their_order():
    a = body(line("V-17", 2), line("DEPOT-A", 3))
    b = body(line("DEPOT-A", 3), line("V-17", 2))
    assert canonical_hash(a) == canonical_hash(b)
    assert canonical_hash(a) != canonical_hash(body(line("V-17", 3), line("DEPOT-A", 2)))
    assert canonical_hash(a) != canonical_hash(body(line("V-17", 2), line("PROCUREMENT", 3)))


# ---- the read-back -----------------------------------------------------------------------------

PARTS = {"PT-01": PartInfo(part_id="PT-01", name="Pressure transducer", unit="pc",
                           min_qty=1, max_qty=8)}
NAMES = {"V-17": "Van 17", "DEPOT-A": "Madhapur depot", "PROCUREMENT": "Procurement"}


def say(lines, language=None, to_order=None):
    return readback.build(body(*lines), PARTS, NAMES, [], language, to_order=to_order)


def test_the_readback_says_per_source_how_many_and_what_waits():
    text, critical = say(
        [line("V-17", 2), line("DEPOT-A", 3), line("PROCUREMENT", 1)],
        to_order={"PT-01@PROCUREMENT": "to be ordered, about 2 to 3 days"})
    assert ("6 Pressure transducer, charged: 2 from Van 17, 3 from Madhapur depot, "
            "1 to be ordered, about 2 to 3 days") in text
    assert {"6", "2", "3", "1"} <= set(critical)


def test_the_readback_in_hinglish_and_telugu_keeps_the_numbers_and_sources():
    lines = [line("V-17", 2), line("DEPOT-A", 3)]
    hi, _ = say(lines, "hi-en")
    te, _ = say(lines, "te-en")
    assert "5 Pressure transducer, charged: 2 Van 17 se, 3 Madhapur depot se" in hi
    assert "5 Pressure transducer, charged: 2 Van 17 nundi, 3 Madhapur depot nundi" in te


def test_a_part_from_one_source_reads_back_as_before():
    text, _ = say([line("V-17", 2)])
    assert "2 Pressure transducer, charged, from Van 17" in text and "in all" not in text


def test_a_split_completion_says_the_sources_too():
    done = DraftBody(work_order_id="WO-1", kind="complete",
                     lines=[line("V-17", 3), line("PROCUREMENT", 1)])
    text, _ = readback.build(done, PARTS, NAMES, [], None)
    assert "Used 4 Pressure transducer, charged: 3 from Van 17, 1 from Procurement" in text
