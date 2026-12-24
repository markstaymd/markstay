#!/usr/bin/env python3
"""Self-tests for the attachment-survival eval.

No network; needs markdown-it-py for the CommonMark checks. Run:  python test_attach.py
Asserts invariants of the resolution model, not brittle exact counts, except
where an exact count is the point (e.g. a deleted block must detach).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import perturb as PB
import resolver as R
from quote import (
    Selector,
    best_match,
    body_score,
    canonical_path,
    context_bonus,
    rank_candidates,
)

HERE = Path(__file__).parent
DOC1 = (HERE.parent / "docs" / "doc1.md").read_text()
ADV = (HERE / "fixtures" / "near_dups.md").read_text()
XSEC = (HERE / "fixtures" / "cross_section_dups.md").read_text()

PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
    else:
        FAIL += 1
        print(f"  FAIL: {name}")


def _run(base, op, strip, threshold=0.5, margin=R.DEFAULT_MARGIN):
    before, pbs = PB.annotate(base)
    anchors = R.build_anchors(before)
    after_pbs, adj = PB.OPERATORS[op](pbs)
    after = PB.serialize(after_pbs, strip=strip)
    truth = PB.default_truth(after_pbs)
    truth.update(adj)
    res = R.resolve(anchors, after, threshold=threshold, margin=margin)
    return anchors, truth, res


def cats(anchors, truth, res):
    out = {
        "correct": 0,
        "wrong": 0,
        "missed": 0,
        "correct_detach": 0,
        "false_attach": 0,
    }
    for a in anchors:
        r, t = res[a.id], truth[a.id]
        if t["accept"] is None:
            out["correct_detach" if r.method == "detached" else "false_attach"] += 1
        elif r.method == "detached":
            out["missed"] += 1
        elif r.target in t["accept"]:
            out["correct"] += 1
        else:
            out["wrong"] += 1
    return out


# --- anchors / parsing reuse ---------------------------------------------


def test_anchors_one_per_block():
    before, pbs = PB.annotate(DOC1)
    anchors = R.build_anchors(before)
    n_blocks = sum(len(pb.ids) for pb in pbs)
    check("one anchor per identified block", len(anchors) == n_blocks)
    check(
        "anchor ids match block ids",
        {a.id for a in anchors} == {i for pb in pbs for i in pb.ids},
    )


def test_subhash_markers_are_not_block_anchors_or_marker_tier_hits():
    before = (
        "Child-addressed body.\n"
        "<!-- stay:child subhash=bogus -->\n\n"
        "Extension-key body.\n"
        "<!-- stay:extension x-subhash=sha256:abcd -->\n"
    )
    anchors = R.build_anchors(before)
    check(
        "subhash marker does not build a block anchor",
        {a.id for a in anchors} == {"extension"},
    )

    external = R.Anchor(
        id="child",
        hash="not-a-body-hash",
        selector=Selector("text that cannot match the after document"),
    )
    result = R.resolve([external], before)["child"]
    check("subhash marker is not a block MARKER-tier hit", result.method != "marker")
    legacy = _legacy_resolve_map([external], before)["child"]
    check(
        "frozen resolver map also refuses a subhash MARKER-tier hit",
        legacy[0] != "marker",
    )


# --- tiers ----------------------------------------------------------------


def test_marker_tier():
    anchors, truth, res = _run(DOC1, "reorder", strip=False)
    check(
        "markers kept -> all resolve by marker",
        all(res[a.id].method == "marker" for a in anchors),
    )
    check(
        "markers kept -> all correct",
        cats(anchors, truth, res)["correct"] == len(anchors),
    )


def test_hash_tier():
    anchors, truth, res = _run(DOC1, "reorder", strip=True)
    check(
        "stripped + reorder -> hash recovers every block",
        all(res[a.id].method == "hash" for a in anchors),
    )
    check(
        "stripped + reorder -> all correct, none wrong",
        cats(anchors, truth, res)["wrong"] == 0,
    )


def test_quote_tier():
    anchors, truth, res = _run(DOC1, "heavy_paraphrase", strip=True)
    used_quote = any(res[a.id].method == "quote" for a in anchors)
    c = cats(anchors, truth, res)
    check("heavy paraphrase exercises the quote tier", used_quote)
    check("heavy paraphrase -> no false attachment on distinct blocks", c["wrong"] == 0)


def test_every_anchor_resolved():
    anchors, _, res = _run(DOC1, "merge", strip=True)
    check("every anchor gets a resolution", all(a.id in res for a in anchors))


# --- structural edits -----------------------------------------------------


def test_delete_detaches():
    anchors, truth, res = _run(DOC1, "delete", strip=True)
    deleted = [a.id for a in anchors if truth[a.id]["accept"] is None]
    check("delete produces at least one detach target", len(deleted) >= 1)
    check(
        "deleted ids resolve to DETACHED",
        all(res[i].method == "detached" for i in deleted),
    )
    check("delete -> no false attach", cats(anchors, truth, res)["false_attach"] == 0)


def test_split_lands_on_a_child():
    anchors, truth, res = _run(DOC1, "split", strip=True)
    split_ids = [a.id for a in anchors if len(truth[a.id]["accept"] or []) > 1]
    check("split marks a multi-child acceptance set", len(split_ids) >= 1)
    for i in split_ids:
        r = res[i]
        check(
            f"split id {i} lands on a child or safely detaches",
            r.method == "detached" or r.target in truth[i]["accept"],
        )


def test_merge_both_ids_to_merged_block():
    # On distinct (non-adversarial) blocks the merged pair should co-locate.
    anchors, truth, res = _run(DOC1, "merge", strip=True)
    check(
        "merge on distinct blocks -> no false attach",
        cats(anchors, truth, res)["false_attach"] == 0,
    )
    check(
        "merge on distinct blocks -> no wrong", cats(anchors, truth, res)["wrong"] == 0
    )


# --- the guard ------------------------------------------------------------


def test_clone_refuses_to_guess():
    # An identical twin with the marker stripped is unrecoverable; the resolver
    # must DETACH rather than coin-flip onto one of the twins.
    anchors, truth, res = _run(DOC1, "clone", strip=True)
    c = cats(anchors, truth, res)
    check("clone never false-attaches", c["wrong"] == 0)
    check("clone forces at least one safe miss (the twin)", c["missed"] >= 1)


def test_margin_guard_reduces_false_attach():
    # The adversarial fixture is the only place a false attach is reachable.
    # Every other block carries a stay, so the edited ids compete against
    # near-duplicates with no stay of their own. With every block stamped,
    # §9.1's exclusive assignment (v1.11) turns the guard-off collisions into
    # contests and nothing is left for the guard to show; through v1.10 the
    # fully stamped run exposed them.
    before, pbs = PB.annotate(ADV)
    anchors = [a for k, a in enumerate(R.build_anchors(before)) if k % 2 == 1]
    after_pbs, adj = PB.OPERATORS["edit_in_place"](pbs)
    after = PB.serialize(after_pbs, strip=True)
    truth = PB.default_truth(after_pbs)
    truth.update(adj)
    res_off = R.resolve(anchors, after, threshold=0.3, margin=0.0)
    res_on = R.resolve(anchors, after, threshold=0.5, margin=0.05)
    wrong_off = cats(anchors, truth, res_off)["wrong"]
    wrong_on = cats(anchors, truth, res_on)["wrong"]
    check("guard off exposes false attachments on near-duplicates", wrong_off > 0)
    check("guard on reduces (or holds) false attachments", wrong_on <= wrong_off)


def test_adversarial_is_harder_than_realistic():
    a1, t1, r1 = _run(DOC1, "edit_in_place", strip=True)
    a2, t2, r2 = _run(ADV, "edit_in_place", strip=True)
    check("realistic blocks: 0 wrong", cats(a1, t1, r1)["wrong"] == 0)
    check(
        "near-duplicate blocks: recovery is strictly harder",
        cats(a2, t2, r2)["wrong"] + cats(a2, t2, r2)["missed"] >= 1,
    )


# --- quote matcher units --------------------------------------------------


def test_quote_matcher():
    cands = [
        "the quick brown fox jumps",
        "a totally different sentence here",
        "the quick brown fox leaps high",
    ]
    idx, score, runner = best_match(Selector(quote="the quick brown fox jumps"), cands)
    check("exact quote wins", idx == 0 and score == 1.0)
    idx2, score2, _ = best_match(Selector(quote="completely unrelated text xyz"), cands)
    check("no good match scores low", score2 < 0.5)


# --- determinism ----------------------------------------------------------


def test_determinism():
    a, t, r1 = _run(ADV, "heavy_paraphrase", strip=True)
    _, _, r2 = _run(ADV, "heavy_paraphrase", strip=True)
    check(
        "resolution is deterministic",
        all(r1[x.id].target == r2[x.id].target for x in a),
    )


# --- CommonMark-tree attachment (SPEC.md §5.2, v1.1) ----------------------


def test_commonmark_loose_list_binds_whole_list():
    # The §5.2 contrast: the `list` stay binds the *last item* under blank-line
    # segmentation but the *whole list* under commonmark. (Both modes yield 3
    # anchors, since only marked blocks anchor and the bare items carry none.)
    before = (
        "Intro paragraph here.\n<!-- stay:intro -->\n\n"
        "- item one\n\n- item two\n\n- item three\n<!-- stay:list -->\n\n"
        "Closing paragraph here.\n<!-- stay:close -->\n"
    )
    a_bl = {a.id: a for a in R.build_anchors(before, mode="blank-line")}
    a_cm = {a.id: a for a in R.build_anchors(before, mode="commonmark")}
    check(
        "blank-line: list stay binds the last item only (the §5.2 limit)",
        a_bl["list"].selector.quote == "- item three",
    )
    check(
        "commonmark: list stay binds the whole loose list",
        all(
            x in a_cm["list"].selector.quote
            for x in ("item one", "item two", "item three")
        ),
    )


def test_commonmark_loose_list_recovers_as_whole_block():
    # Strip every marker and move the loose list to the top. commonmark mode must
    # recover the whole list as a single block via the hash tier, no false attach.
    before = (
        "Intro paragraph here.\n<!-- stay:intro -->\n\n"
        "- item one\n\n- item two\n\n- item three\n<!-- stay:list -->\n\n"
        "Closing paragraph here.\n<!-- stay:close -->\n"
    )
    after = (
        "- item one\n\n- item two\n\n- item three\n\n"
        "Intro paragraph here.\n\nClosing paragraph here.\n"
    )
    anchors = R.build_anchors(before, mode="commonmark")
    res = R.resolve(anchors, after, mode="commonmark")
    check("loose list recovered by the hash tier", res["list"].method == "hash")
    after_blocks = [
        b for b in R.L.parse_document(after, mode="commonmark") if b.index >= 0
    ]
    tgt = after_blocks[res["list"].target].content
    check(
        "recovered target is the whole list", "item one" in tgt and "item three" in tgt
    )
    check(
        "every other stay also recovered (no detach on a survivor)",
        res["intro"].method == "hash" and res["close"].method == "hash",
    )


def test_commonmark_blank_line_fence_recovers_as_whole_block():
    before = (
        "Lead-in line.\n<!-- stay:lead -->\n\n"
        "```py\nx = 1\n\ny = 2\n```\n<!-- stay:code -->\n"
    )
    after = (
        "```py\nx = 1\n\ny = 2\n```\n\nLead-in line.\n"  # markers stripped, fence moved
    )
    anchors = R.build_anchors(before, mode="commonmark")
    check("fence with internal blank is one anchor", len(anchors) == 2)
    res = R.resolve(anchors, after, mode="commonmark")
    check("blank-line fence recovered by the hash tier", res["code"].method == "hash")


# --- section-structure operators (PB.SECTION_OPERATORS) --------------------
# These exist to price a resolver that uses heading position as evidence, so
# what each one must preserve is the interesting part, not the counts it emits.


def test_heading_level_reads_atx_and_setext():
    check("ATX level", PB.heading_level("## Persist") == 2)
    check("ATX deep level", PB.heading_level("##### Deep") == 5)
    check("setext h1", PB.heading_level("Title\n=====") == 1)
    check("setext h2", PB.heading_level("Appendix\n--------") == 2)
    check("paragraph is not a heading", PB.heading_level("Just prose.") == 0)
    check("a thematic break is not a setext heading", PB.heading_level("---") == 0)
    check(
        "hash without a space is not an ATX heading",
        PB.heading_level("#notaheading") == 0,
    )


def test_cross_section_move_keeps_every_id_and_block():
    _, pbs = PB.annotate(XSEC)
    out, adj = PB.cross_section_move(pbs)
    check("move drops no block", len(out) == len(pbs))
    check(
        "move drops no id",
        sorted(i for p in out for i in p.ids) == sorted(i for p in pbs for i in p.ids),
    )
    check(
        "move overrides no ground truth (SPEC.md 2.2: movement is survivable)",
        adj == {},
    )
    check("something actually moved", [p.text for p in out] != [p.text for p in pbs])


def test_section_move_relocates_a_whole_section_intact():
    _, pbs = PB.annotate(XSEC)
    out, _ = PB.section_move(pbs)
    check(
        "section move preserves the multiset of blocks",
        sorted(p.text for p in out) == sorted(p.text for p in pbs),
    )
    heads = [i for i, p in enumerate(out) if PB.heading_level(p.text)]
    moved = out[heads[-1] :] if heads else []
    check(
        "the relocated section still leads with its heading",
        bool(moved) and PB.heading_level(moved[0].text) > 0,
    )


def test_heading_rename_keeps_levels_and_ids():
    _, pbs = PB.annotate(XSEC)
    out, _ = PB.heading_rename(pbs)
    before = [PB.heading_level(p.text) for p in pbs]
    check(
        "rename preserves every heading level",
        before == [PB.heading_level(p.text) for p in out],
    )
    check("rename preserves block count", len(out) == len(pbs))
    renamed = [a.text != b.text for a, b in zip(pbs, out)]
    check("rename touches some headings but not all", any(renamed))
    check(
        "rename touches no body block",
        all(
            not changed or PB.heading_level(a.text) for a, changed in zip(pbs, renamed)
        ),
    )


def test_heading_delete_forces_its_own_id_to_detach():
    _, pbs = PB.annotate(XSEC)
    out, adj = PB.heading_delete(pbs)
    check("delete removes exactly one block", len(out) == len(pbs) - 1)
    check(
        "the deleted heading's id must detach",
        len(adj) == 1 and all(v["accept"] is None for v in adj.values()),
    )
    gone = set(i for p in pbs for i in p.ids) - set(i for p in out for i in p.ids)
    check("the detaching id is the deleted heading's", gone == set(adj))


def test_cross_section_fixture_is_segmenter_agnostic():
    bl = [b.content for b in R.L.parse_document(XSEC) if b.index >= 0]
    cm = [
        b.content for b in R.L.parse_document(XSEC, mode="commonmark") if b.index >= 0
    ]
    check("fixture parses identically under both segmenters (SPEC.md 5.4)", bl == cm)


def test_cross_section_fixture_holds_both_twin_classes():
    """The fixture is only useful if it contains the case the mechanism targets
    *and* the case it provably cannot touch. Assert both are present, so a later
    edit cannot quietly turn it into a one-sided corpus."""
    import run_attach_eval as RA

    shape = RA.fixture_shape(XSEC, 1)
    check(
        "has cross-section rivals (the target class)", shape["cross_section_blocks"] > 0
    )
    check(
        "has same-section-only rivals (the negative control)",
        shape["same_section_only_blocks"] > 0,
    )
    check(
        "has uncontested blocks (the regression guard)", shape["uncontested_blocks"] > 0
    )
    check(
        "clears the ~1% bar's sizing rule at 13 operators",
        shape["cross_section_blocks"] * 13 >= 300,
    )


# --- the heading-path experiment (all flags default to off) ----------------


def _resolve_all(base, op, **kw):
    before, pblocks = PB.annotate(base)
    after_pblocks, adj = {**PB.OPERATORS, **PB.SECTION_OPERATORS}[op](pblocks)
    after = PB.serialize(after_pblocks, strip=True)
    anchors = R.build_anchors(before)
    truth = PB.default_truth(after_pblocks)
    truth.update(adj)
    return R.resolve(anchors, after, **kw), truth, anchors


def _same(a, b):
    return all(a[k].method == b[k].method and a[k].target == b[k].target for k in a)


def test_heading_off_is_the_shipped_resolver():
    """The experiment must be invisible when it is off, or every arm is
    measured against a control that already moved."""
    for op in ("edit_in_place", "merge", "clone"):
        base_res, _, _ = _resolve_all(ADV, op)
        off, _, _ = _resolve_all(ADV, op, heading_path="off")
        check(f"{op}: heading_path=off matches the default", _same(base_res, off))


def test_no_stored_path_makes_every_arm_inert():
    """An anchor with no heading path has no heading evidence. Without this
    guard a bonus arm rewards every candidate for matching the empty path, and
    a filter arm keeps only candidates that are equally unscoped."""
    import heading_arms as HA

    flat = HA.strip_headings(DOC1)
    for op in ("edit_in_place", "clone"):
        control, _, anchors = _resolve_all(flat, op)
        check(
            f"{op}: no anchor stored a path", all(not a.heading_path for a in anchors)
        )
        for mode in ("bonus", "penalty", "filter"):
            arm, _, _ = _resolve_all(flat, op, heading_path=mode)
            check(f"{op}: {mode} is inert with no stored path", _same(control, arm))


def test_blockquote_nested_headings_do_not_scope_blocks():
    """A heading inside a blockquote does not change outer structure, so a
    document written that way carries no paths and every arm stays inert."""
    md = (
        "> # Quoted heading\n\nThe ingest stage validates each record before "
        "the queue accepts it.\n\n> ## Another quoted heading\n\nThe dispatch "
        "stage validates each record before the queue accepts it.\n"
    )
    control, _, anchors = _resolve_all(md, "edit_in_place")
    check("blockquote headings store no path", all(not a.heading_path for a in anchors))
    for mode in ("bonus", "penalty", "filter"):
        arm, _, _ = _resolve_all(md, "edit_in_place", heading_path=mode)
        check(f"blockquote headings: {mode} is inert", _same(control, arm))


def test_penalty_cannot_lift_a_candidate_over_the_commit_threshold():
    """The bonus form can: body at the noise floor plus a full context stack
    plus a heading bonus can cross 0.5 on non-body evidence. A penalty only ever
    lowers a mismatched candidate, so the commit bar stays a body-score bar."""
    sel = Selector(
        quote="the ingest stage validates each record",
        heading_path=("Deploy", "Ingest"),
    )
    cands = ["something else entirely, unrelated words here", "and another one"]
    paths = [["Deploy", "Ingest"], ["Other"]]
    _, base, _ = best_match(sel, cands)
    _, bonus, _ = best_match(sel, cands, paths, heading_bonus=0.12)
    _, penalty, _ = best_match(sel, cands, paths, heading_penalty=0.12)
    check("a bonus raises the winning score", bonus >= base)
    check("a penalty never raises it", penalty <= base)


def test_a_uniform_bonus_is_not_a_no_op_under_the_clamp():
    """Why the penalty form exists. On a single-section document every
    candidate matches, so the preference carries no information; a bonus still
    pushes both the best and the runner-up into the clamp's 1.0 ceiling, which
    collapses the margin and detaches. The negative control caught this."""
    detached = lambda r: sum(1 for x in r.values() if x.method == "detached")
    moved = False
    for op in PB.OPERATORS:
        control, _, _ = _resolve_all(ADV, op)
        bonus, _, _ = _resolve_all(ADV, op, heading_path="bonus")
        penalty, _, _ = _resolve_all(ADV, op, heading_path="penalty")
        moved = moved or detached(bonus) > detached(control)
        check(
            f"{op}: a penalty leaves the single-section control untouched",
            _same(control, penalty),
        )
    check("a clamped bonus detaches more on a single-section document", moved)


def test_a_filter_cannot_recover_a_block_that_changed_section():
    """SPEC.md §2.2: a stay MUST survive movement within a document. The
    operator moves the fixture's most distinctive paragraph into another section
    and drifts it, so only the quote tier can recover it. A preference does; a
    filter cannot, by construction, which is why arm C is priced and not
    shipped."""
    op = "cross_section_move_edit"
    control, truth, _ = _resolve_all(XSEC, op)
    moved = [
        i
        for i, t in truth.items()
        if control[i].method == "quote" and control[i].target in (t["accept"] or ())
    ]
    check("the shipped resolver recovers a moved, drifted block by quote", bool(moved))
    pen, _, _ = _resolve_all(XSEC, op, heading_path="penalty")
    filt, _, _ = _resolve_all(XSEC, op, heading_path="filter")
    check(
        "a penalty still recovers it",
        all(pen[i].target == control[i].target for i in moved),
    )
    check(
        "a filter detaches at least one of them",
        any(filt[i].method == "detached" for i in moved),
    )


def test_heading_paths_compare_component_by_component():
    """A joined string leaves the delimiter and its escaping unspecified, and
    lets a one-component path collide with a two-component one."""
    from quote import canonical_path

    check(
        "a/b is not the same path as a then b",
        canonical_path(["a/b"]) != canonical_path(["a", "b"]),
    )
    check(
        "emphasis does not change a path",
        canonical_path(["**Rollback**"]) == canonical_path(["Rollback"]),
    )


# --- detached diagnostics, protected by the pre-change oracle ----------------


def _legacy_best_match(
    sel,
    candidates,
    candidate_paths=None,
    heading_bonus=0.0,
    heading_penalty=0.0,
    heading_filter=False,
    heading_gate=0.0,
    clamp=True,
):
    """Frozen copy of the matcher before ranked candidates were added."""
    spath = canonical_path(sel.heading_path) if sel.heading_path else None
    cpaths = (
        [canonical_path(p) for p in candidate_paths]
        if candidate_paths is not None and spath is not None
        else None
    )
    scored = []
    for i, candidate in enumerate(candidates):
        score = body_score(sel, candidate)
        previous = candidates[i - 1] if i > 0 else ""
        following = candidates[i + 1] if i + 1 < len(candidates) else ""
        total = score + context_bonus(sel, previous, following)
        if cpaths is not None:
            match = cpaths[i] == spath
            if heading_filter and not match:
                continue
            if score >= heading_gate:
                if heading_bonus and match:
                    total += heading_bonus
                if heading_penalty and not match:
                    total -= heading_penalty
        scored.append((total, i))
    if not scored:
        return -1, 0.0, 0.0
    scored.sort(reverse=True)
    best_score, best_index = scored[0]
    runner_up = scored[1][0] if len(scored) > 1 else 0.0
    if not clamp:
        return best_index, best_score, runner_up
    return best_index, min(best_score, 1.0), min(runner_up, 1.0)


def _legacy_resolve_map(
    anchors, after_md, threshold=R.DEFAULT_THRESHOLD, margin=R.DEFAULT_MARGIN
):
    """Frozen committed ``id -> (method, target)`` block-resolver map."""
    blocks = [b for b in R.L.parse_document(after_md) if b.index >= 0]
    bodies = [b.content for b in blocks]
    surviving = {}
    for index, block in enumerate(blocks):
        for marker in block.markers:
            if marker.id and not marker.malformed and not marker.has_subhash:
                surviving.setdefault(marker.id, index)
    hash_to_indices = {}
    for index, body in enumerate(bodies):
        hash_to_indices.setdefault(R.L.body_hash(body), []).append(index)
    out = {}
    for anchor in anchors:
        if anchor.id in surviving:
            out[anchor.id] = ("marker", surviving[anchor.id])
            continue
        hits = hash_to_indices.get(anchor.hash, [])
        if len(hits) == 1:
            out[anchor.id] = ("hash", hits[0])
            continue
        index, score, runner = _legacy_best_match(anchor.selector, bodies)
        if index >= 0 and score >= threshold and score - runner >= margin:
            out[anchor.id] = ("quote", index)
        else:
            out[anchor.id] = ("detached", None)
    return out


def _corpus_vectors(category):
    root = HERE.parents[1] / "conformance"
    for tier in ("spec", "gen"):
        path = root / tier / f"{category}.json"
        if path.exists():
            yield from json.loads(path.read_text())["vectors"]


def test_ranked_matcher_is_bit_identical_to_the_frozen_oracle():
    direct = [
        (Selector("same"), ["same", "same"]),
        (Selector("same"), ["same", "same", "same"]),
        (Selector("missing"), []),
    ]
    for selector, candidates in direct:
        assert best_match(selector, candidates) == _legacy_best_match(
            selector, candidates
        )

    for vector in _corpus_vectors("score"):
        if vector["fn"] != "best_match":
            continue
        selector = Selector(
            vector["quote"], prefix=vector["prefix"], suffix=vector["suffix"]
        )
        candidates = vector["candidates"]
        assert best_match(selector, candidates) == _legacy_best_match(
            selector, candidates
        )

    selector = Selector("body", heading_path=("Section",))
    candidates = ["body", "body"]
    paths = [("Other",), ("Section",)]
    for kwargs in (
        {"candidate_paths": paths, "heading_bonus": 0.12},
        {"candidate_paths": paths, "heading_penalty": 0.12},
        {"candidate_paths": paths, "heading_filter": True},
        {"candidate_paths": paths, "heading_bonus": 0.12, "heading_gate": 1.1},
        {"clamp": False},
    ):
        assert best_match(selector, candidates, **kwargs) == _legacy_best_match(
            selector, candidates, **kwargs
        )


def _decisions(res):
    return {k: (r.method, r.target, r.score, r.reason) for k, r in res.items()}


def test_anchor_order_is_inert_over_every_corpus():
    """SPEC.md §9.1 (v1.11) evaluates every stay at a tier before any commit at
    that tier takes effect, so no decision may depend on the order the anchors
    arrive in. That holds for a baseline whose ids are unique. A baseline that
    repeats an id collapses to one anchor per id, the last read, before tier 1,
    so reversing it changes which anchor survives and nothing else: for those
    vectors the test checks that the reversed list resolves exactly as one
    first-read anchor per id does, in forward order. Through v1.10 this test also pinned the committed map to the
    frozen ladder (`_legacy_resolve_map`); exclusive assignment changes that map
    on purpose, and the corpus now pins it instead. Checked over every resolve
    vector and over the near-duplicate fixture under the edits that make stays
    compete for blocks, markers stripped and every other one kept."""
    for vector in _corpus_vectors("resolve"):
        anchors = R.build_anchors(vector["before"])
        kw = {
            "threshold": vector.get("threshold", R.DEFAULT_THRESHOLD),
            "margin": vector.get("margin", R.DEFAULT_MARGIN),
        }
        forward = R.resolve(anchors, vector["after"], **kw)
        assert {
            k: {"method": r.method, "target": r.target}
            for k, r in forward.items()
        } == {
            k: {"method": v["method"], "target": v["target"]}
            for k, v in vector["resolutions"].items()
        }, vector["name"]
        backward = R.resolve(list(reversed(anchors)), vector["after"], **kw)
        ids = [a.id for a in anchors]
        if len(set(ids)) == len(ids):
            assert _decisions(backward) == _decisions(forward), vector["name"]
        else:
            first_read: dict = {}
            for a in anchors:  # the first anchor read per id, in forward order
                first_read.setdefault(a.id, a)
            first_read = list(first_read.values())
            assert _decisions(backward) == _decisions(
                R.resolve(first_read, vector["after"], **kw)
            ), vector["name"]

    before, blocks = PB.annotate(ADV)
    anchors = R.build_anchors(before)
    ops = {**PB.OPERATORS, **PB.EXCL_OPERATORS, **PB.TWIN_EDIT_OPERATORS}
    for name in ("edit_in_place", "merge", "copy_above", "copy_above_edit_original",
                 "replace_related", "edit_into_twin"):
        after_blocks, _ = ops[name](blocks)
        for kept in (None, 0, 1):
            shown = [
                PB.PBlock(text=pb.text, ids=[
                    i for i in pb.ids
                    if kept is not None and int(i[1:].split("-")[0]) % 2 == kept
                ])
                for pb in after_blocks
            ]
            after = PB.serialize(shown, strip=kept is None)
            forward = R.resolve(anchors, after)
            backward = R.resolve(list(reversed(anchors)), after)
            check(f"{name}, kept parity {kept}: anchor order is inert",
                  _decisions(backward) == _decisions(forward))


def test_block_contest_and_merge_test_edges():
    """SPEC.md §9.1 (v1.11): stays selecting one block at the QUOTE tier detach as
    `contested` unless their quotes fit disjointly; the merge test's edges are
    pinned here where a vector cannot reach them (an empty quote scores 0 and
    never contends)."""
    before = (
        "Same body here.\n<!-- stay:a -->\n\nDifferent middle block.\n<!-- stay:m -->\n\n"
        "Same body here.\n<!-- stay:b -->\n"
    )
    after = "Same body here.\n\nDifferent middle block.\n<!-- stay:m -->\n"
    res = R.resolve(R.build_anchors(before), after)
    check("collapsed twins both detach as contested",
          all(res[k].method == "detached" and res[k].reason == "contested"
              and res[k].score == 1.0 for k in ("a", "b")))
    merged = R.resolve(R.build_anchors(before), "Same body here.\nSame body here.\n")
    check("two copies of the twin text hold both stays",
          all(merged[k].method == "quote" and merged[k].target == 0 for k in ("a", "b")))
    check("an empty quote never fits", not R.disjoint_in("abc", ["", "abc"]))
    check("greedy trap fits", R.disjoint_in("abcdef abcd", ["abcd", "bcde"]))
    check("half-open spans touch", R.disjoint_in("abcdef", ["abc", "def"]))
    check("overlapping spans do not fit", not R.disjoint_in("abcdef", ["abcd", "cdef"]))
    check("equal quotes need two occurrences", not R.disjoint_in("abc", ["abc", "abc"]))
    check("the cap is 16", R.MERGE_CONTENDER_CAP == 16
          and R.disjoint_in("a" * 16, ["a"] * 16)
          and not R.disjoint_in("a" * 17, ["a"] * 17))


def test_reference_is_the_chosen_exclusivity_arm():
    """`resolver.resolve` is `excl_arms`'s `t23dk+carriers`, the form finding 9
    priced and v1.11 chose. The arm was measured, the reference ships, so they must
    not drift apart. Checked with reasons, on the two fixtures where stays compete,
    under every operator the arm runs, markers stripped and every other one kept.
    The arm has no merge contender cap, so the two differ by design above 16
    contenders, which needs a below-default threshold; the conformance vector
    `merge-exemption-fails-above-16-contenders` pins the reference there."""
    import excl_arms as X

    flags = dict(X.ARMS)[X.CHOSEN]
    for base in (ADV, (HERE / "fixtures" / "cross_section_dups.md").read_text()):
        before, pbs = PB.annotate(base)
        anchors = R.build_anchors(before)
        for name, op in sorted(X.ALL_OPS.items()):
            after_pbs, _ = op(pbs)
            for kept in (None, 0, 1):
                stamped = {a.id for k, a in enumerate(anchors)
                           if kept is not None and k % 2 == kept}
                shown = [PB.PBlock(text=pb.text, ids=[i for i in pb.ids if i in stamped])
                         for pb in after_pbs]
                after = PB.serialize(shown, strip=kept is None)
                live = R.resolve(anchors, after)
                arm = X.resolve(anchors, after, **flags)
                assert _decisions(live) == _decisions(arm), (name, kept)


def test_detached_reason_and_candidate_policy():
    before = "Repeated body.\n<!-- stay:a -->\n"
    anchor = R.build_anchors(before)

    ambiguous = R.resolve(anchor, "Repeated body.\n\nRepeated body.\n")["a"]
    assert ambiguous.method == "detached"
    assert ambiguous.reason == "ambiguous"
    assert [candidate.target for candidate in ambiguous.candidates] == [1, 0]
    assert ambiguous.runner_up_score == 1.0
    assert all(
        candidate.provenance == "independent-per-anchor"
        for candidate in ambiguous.candidates
    )
    assert all(
        candidate.evidence[0].code == "body_similarity"
        for candidate in ambiguous.candidates
    )

    unmatched = R.resolve(anchor, "xxxxxxxxxxxxxxxxxxxxxxxx\n")["a"]
    assert unmatched.method == "detached"
    assert unmatched.reason == "unmatched"
    assert unmatched.candidates == []

    empty = R.resolve(anchor, "")["a"]
    assert empty.reason == "unmatched"
    assert empty.score == 0.0
    assert empty.candidates == []

    attached_before = "Alpha.\n<!-- stay:a -->\n\nBeta.\n<!-- stay:b -->\n"
    attached = R.resolve(R.build_anchors(attached_before), attached_before)
    assert all(result.reason is None for result in attached.values())
    assert all(result.candidates == [] for result in attached.values())


def test_attached_quote_preserves_its_actual_runner_up_score():
    before = "The deploy retries three times.\n<!-- stay:a -->\n"
    after = (
        "The deployment retries failed work three times.\n\n"
        "Rollback uses the previous image.\n"
    )
    result = R.resolve(R.build_anchors(before), after)["a"]
    expected = best_match(
        R.build_anchors(before)[0].selector,
        [
            "The deployment retries failed work three times.",
            "Rollback uses the previous image.",
        ],
    )
    assert result.method == "quote"
    assert result.runner_up_score == expected[2]
    assert result.runner_up_score > 0.0


def test_ranked_candidates_can_retain_global_targets_for_a_subset():
    ranked = rank_candidates(
        Selector("same"),
        ["same", "same"],
        targets=[4, 11],
        provenance="parent-snapshot",
    )
    assert [candidate.target for candidate in ranked] == [11, 4]
    assert all(candidate.provenance == "parent-snapshot" for candidate in ranked)
    contextual = rank_candidates(
        Selector("same", prefix="before", suffix="after"),
        ["same", "same"],
        targets=[4, 11],
        provenance="parent-snapshot",
    )
    assert {
        evidence.code for candidate in contextual for evidence in candidate.evidence
    } >= {"candidate_prefix_context", "candidate_suffix_context"}
    duplicate_ranking = rank_candidates(Selector("same"), ["same", "same", "same"])
    assert [candidate.target for candidate in duplicate_ranking] == [2, 1, 0]


def test_ambiguous_candidates_exclude_the_exact_margin_boundary():
    ranked = [
        R.Candidate(0, 0.80),
        R.Candidate(1, 0.76),
        R.Candidate(2, 0.75),
    ]
    assert [
        candidate.target for candidate in R._ambiguous_candidates(ranked, 0.05)
    ] == [0, 1]


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    total = PASS + FAIL
    print(f"{PASS}/{total} checks passed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
