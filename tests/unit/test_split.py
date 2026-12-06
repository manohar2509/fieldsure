"""S1d: the server splits one need across sources; every rule has a positive and a negative test."""
import pytest

from services.core.domain import split
from services.core.domain.contracts import ApplyDraftPatch, DraftLine, ErrorCode, ToolContext
from services.core.domain.rules.patching import Catalog, apply_patch

SOURCES = {"V-17": "van", "V-22": "van", "DEPOT-A": "depot", "DEPOT-B": "depot",
           "PROCUREMENT": "procurement"}
CTX = ToolContext(session_id="s", turn_id=0)


def stock(**levels):
    return {(w.replace("_", "-"), "PT-01"): q for w, q in levels.items()}


def plan(qty, levels, van="V-17"):
    return split.plan("PT-01", qty, SOURCES, levels, van)


def as_pairs(portions):
    return [(p.warehouse_id, p.qty) for p in portions]


def test_the_van_fills_first_then_the_depot_then_the_order():
    levels = {("V-17", "PT-01"): 2, ("DEPOT-A", "PT-01"): 3}
    assert as_pairs(plan(6, levels)) == [("V-17", 2), ("DEPOT-A", 3), ("PROCUREMENT", 1)]


def test_a_need_the_van_covers_is_one_portion_even_when_a_depot_could_too():
    levels = {("V-17", "PT-01"): 5, ("DEPOT-A", "PT-01"): 9}
    assert as_pairs(plan(4, levels)) == [("V-17", 4)]


def test_a_depot_covers_what_the_van_lacks_and_nothing_is_ordered():
    levels = {("V-17", "PT-01"): 1, ("DEPOT-A", "PT-01"): 2}
    assert as_pairs(plan(3, levels)) == [("V-17", 1), ("DEPOT-A", 2)]


def test_two_depots_fill_in_id_order():
    levels = {("DEPOT-A", "PT-01"): 1, ("DEPOT-B", "PT-01"): 5}
    assert as_pairs(plan(4, levels)) == [("DEPOT-A", 1), ("DEPOT-B", 3)]


def test_no_stock_anywhere_orders_the_whole_need():
    assert as_pairs(plan(3, {})) == [("PROCUREMENT", 3)]


def test_the_portions_always_add_up_to_the_need():
    levels = {("V-17", "PT-01"): 2, ("DEPOT-A", "PT-01"): 1, ("DEPOT-B", "PT-01"): 4}
    for need in range(1, 12):
        portions = plan(need, levels)
        assert sum(p.qty for p in portions) == need and all(p.qty > 0 for p in portions)
        assert all(type(p.qty) is int for p in portions)


def test_another_technicians_van_is_not_used_when_the_own_van_is_known():
    levels = {("V-22", "PT-01"): 9}
    assert as_pairs(plan(2, levels, van="V-17")) == [("PROCUREMENT", 2)]


def test_every_van_is_offered_when_the_own_van_is_unknown():
    levels = {("V-22", "PT-01"): 9}
    assert as_pairs(plan(2, levels, van=None)) == [("V-22", 2)]


def test_without_a_procurement_source_a_short_need_has_no_plan():
    sources = {"V-17": "van", "DEPOT-A": "depot"}
    assert split.plan("PT-01", 3, sources, {("V-17", "PT-01"): 1}, "V-17") is None
    assert split.plan("PT-01", 1, sources, {("V-17", "PT-01"): 1}, "V-17") == [
        split.Portion("V-17", 1)]


def test_a_cancelled_quantity_comes_off_the_order_first_and_the_van_last():
    kinds = {"V-17": "van", "DEPOT-A": "depot", "PROCUREMENT": "procurement"}
    assert split.cancel_order(kinds, ["V-17", "DEPOT-A", "PROCUREMENT"]) == [
        "PROCUREMENT", "DEPOT-A", "V-17"]


def test_the_sentence_says_how_many_come_from_where_in_three_languages():
    for language, expected in {
        "en": "6 Compressor, charged: 2 from Van 17, 3 from Madhapur depot, "
              "1 to be ordered, about 2 to 3 days",
        "hi-en": "6 Compressor, charged: 2 Van 17 se, 3 Madhapur depot se, "
                 "1 mangwana hai, lagbhag 2 to 3 din",
        "te-en": "6 Compressor, charged: 2 Van 17 nundi, 3 Madhapur depot nundi, "
                 "1 order cheyali, dadapu 2 to 3 rojulu",
    }.items():
        from services.core.domain import procurement
        order = procurement.to_order_phrase(2, 3, language)
        phrases = [split.portion_phrase("2", "Van 17", None, language),
                   split.portion_phrase("3", "Madhapur depot", None, language),
                   split.portion_phrase("1", "PROCUREMENT", order, language)]
        assert split.split_sentence("6", "Compressor", "charged", phrases) == expected


# ---- the patch ---------------------------------------------------------------------------------

def catalog(levels, van="V-17"):
    def planner(part_id, qty):
        portions = split.plan(part_id, qty, SOURCES, levels, van)
        return [(p.warehouse_id, p.qty) for p in portions] if portions else None
    return Catalog(limits={"PT-01": (1, 8), "EV-01": (1, 2)}, warehouses=frozenset(SOURCES),
                   fitted=frozenset({"PT-01", "EV-01"}), plan=planner)


LEVELS = {("V-17", "PT-01"): 2, ("DEPOT-A", "PT-01"): 3}


def patch(lines, cat=None, **kw):
    return apply_patch(lines, ApplyDraftPatch(ctx=CTX, **kw), cat or catalog(LEVELS))


def pairs(lines):
    return [(ln.warehouse_id, ln.qty) for ln in lines if ln.part_id == "PT-01"]


def test_a_need_without_a_source_becomes_one_line_per_portion():
    lines = patch([], add=[DraftLine(part_id="PT-01", qty=6)])
    assert pairs(lines) == [("V-17", 2), ("DEPOT-A", 3), ("PROCUREMENT", 1)]


def test_a_named_source_stays_one_line_and_is_not_split():
    lines = patch([], add=[DraftLine(part_id="PT-01", qty=6, warehouse_id="DEPOT-A")])
    assert pairs(lines) == [("DEPOT-A", 6)]


def test_without_a_planner_a_line_with_no_source_is_kept_as_it_was():
    plain = Catalog(limits={"PT-01": (1, 8)}, warehouses=frozenset(SOURCES),
                    fitted=frozenset({"PT-01"}))
    assert pairs(patch([], plain, add=[DraftLine(part_id="PT-01", qty=6)])) == [(None, 6)]


def test_the_same_part_and_source_twice_is_a_duplicate():
    first = patch([], add=[DraftLine(part_id="PT-01", qty=1, warehouse_id="V-17")])
    again = patch(first, add=[DraftLine(part_id="PT-01", qty=1, warehouse_id="V-17")])
    assert again.code is ErrorCode.DUPLICATE_LINE


def test_a_part_already_on_the_draft_cannot_be_added_again_without_a_source():
    first = patch([], add=[DraftLine(part_id="PT-01", qty=1, warehouse_id="V-17")])
    assert patch(first, add=[DraftLine(part_id="PT-01", qty=1)]).code is ErrorCode.DUPLICATE_LINE


def test_a_second_named_source_is_allowed_for_a_part():
    first = patch([], add=[DraftLine(part_id="PT-01", qty=1, warehouse_id="V-17")])
    both = patch(first, add=[DraftLine(part_id="PT-01", qty=2, warehouse_id="DEPOT-A")])
    assert pairs(both) == [("V-17", 1), ("DEPOT-A", 2)]


def test_the_total_of_all_portions_must_stay_within_the_part_limits():
    assert patch([], add=[DraftLine(part_id="PT-01", qty=9)]).code is ErrorCode.QTY_OUT_OF_RANGE
    first = patch([], add=[DraftLine(part_id="PT-01", qty=6, warehouse_id="V-17")])
    over = patch(first, add=[DraftLine(part_id="PT-01", qty=3, warehouse_id="DEPOT-A")])
    assert over.code is ErrorCode.QTY_OUT_OF_RANGE


def test_a_new_quantity_for_a_split_part_is_split_again_by_the_server():
    split_lines = patch([], add=[DraftLine(part_id="PT-01", qty=6)])
    again = patch(split_lines, set_qty={"PT-01": 4})
    assert pairs(again) == [("V-17", 2), ("DEPOT-A", 2)]


def test_a_new_quantity_for_a_one_source_part_changes_that_line_only():
    single = patch([], add=[DraftLine(part_id="PT-01", qty=2, warehouse_id="V-17")])
    assert pairs(patch(single, set_qty={"PT-01": 3})) == [("V-17", 3)]


def test_removing_a_split_part_removes_every_portion():
    split_lines = patch([], add=[DraftLine(part_id="PT-01", qty=6),
                                 DraftLine(part_id="EV-01", qty=1, warehouse_id="V-17")])
    left = patch(split_lines, remove_part_ids=["PT-01"])
    assert [ln.part_id for ln in left] == ["EV-01"]
    assert patch(left, remove_part_ids=["PT-01"]).code is ErrorCode.UNKNOWN_LINE
