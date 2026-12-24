"""Guardrail: the demo's correctness claims, asserted from the frozen fixture so
they stay true with no API key.

Replays `demo_fixture.json` (real LLM edits captured once) and asserts:

* **parity** , markstay re-embeds EXACTLY the block-content-hash baseline at every
  edit intensity (delta 0); the headline is correctness, not a savings figure;
* **movement = free** , a section reorder yields zero markstay re-embeds;
* **duplicates kept distinct** , a doc with two byte-identical blocks stores 3
  markstay records vs the content-hash baseline's 2 (one block collapsed);
* **stable id across change** , a real edit that flips a block's §8 hash leaves
  its stay id unchanged (the durable handle);
* **same output on every run** , plain and ``--json`` output do not depend on
  Python's per-process hash seed;
* **splitter rows** , section 3's chunk and re-embed counts, the only use of
  ``langchain-text-splitters``;
* **capture writes this fixture** , the capture script, fed the frozen rewrites
  in place of a model, writes the same fields (skipped where it is not shipped).
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys

import pytest

import demo
from chunker import chunk

# the block-hash baseline deliberately uses index()'s default sha1 key; its
# not-collision-resistant warning is irrelevant to a cache-identity test.
pytestmark = pytest.mark.filterwarnings("ignore:.*SHA-1.*")

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "demo_fixture.json")


@pytest.fixture(scope="module")
def fx():
    return json.load(open(FIXTURE, encoding="utf-8"))


def test_fixture_markers_were_preserved(fx):
    # the capture rejects dropped/relocated markers; assert the frozen copy is clean.
    for rw in fx["rewrites"]:
        assert rw["marker_issues"] == [], (rw["doc"], rw["task"], rw["marker_issues"])


def test_reembed_parity_with_block_hash_baseline(fx):
    """The decisive framing-B fact: markstay does not beat a content hash at the
    skip-unchanged game , it ties it, at every intensity."""
    for rw in fx["rewrites"]:
        r = demo.replay_rewrite(rw)
        assert r["markstay_reembed"] == r["blockhash_reembed"], (rw["doc"], rw["task"])


def test_reembed_distribution_is_honest(fx):
    """Localized edits reuse most embeddings; heavy rewrites reuse few. Both ends
    present (no cherry-pick): at least one near-total-reuse and one heavy row."""
    reused_fracs = []
    for rw in fx["rewrites"]:
        r = demo.replay_rewrite(rw)
        reused_fracs.append(r["reused"] / r["blocks"])
    assert max(reused_fracs) >= 0.9, "expected a localized edit that reuses most chunks"
    assert min(reused_fracs) <= 0.6, "expected a heavy rewrite that reuses few chunks"


def test_movement_is_free(fx):
    rw = next(r for r in fx["rewrites"] if r["task"] == "copyedit")
    m = demo.movement_case(rw)
    assert m["markstay_reembed"] == 0
    assert m["blockhash_reembed"] == 0  # parity property: free for both


def test_duplicate_blocks_kept_distinct():
    d = demo.duplicate_case()
    assert d["blocks"] == 3
    assert d["blockhash_records"] == 2  # the two identical blocks collapse to one
    assert d["markstay_records"] == 3   # markstay keeps both, distinct ids


def test_stable_id_survives_content_change(fx):
    s = demo.stable_id_case(fx["rewrites"])
    assert s is not None, "no changed block found in the fixture (capture too light?)"
    assert s["hash_before"] != s["hash_after"]  # the content really changed
    assert s["id"]                              # and the id is the durable handle


def test_stable_id_example_is_the_first_changed_block(fx):
    """Checked on each rewrite alone: most change several blocks, so set order picks
    the wrong one somewhere under almost every hash seed."""
    several = 0
    for rw in fx["rewrites"]:
        after = {c.id: c.body_hash
                 for c in chunk(demo.restamp(rw["after"]).text, rw["doc"])}
        changed = [c.id for c in chunk(rw["before"], rw["doc"])
                   if c.id in after and after[c.id] != c.body_hash]
        several += len(changed) > 1
        s = demo.stable_id_case([rw])
        assert (s and s["id"]) == (changed[0] if changed else None), (rw["doc"], rw["task"])
    assert several >= 4, "too few rewrites change several blocks to test the order"


@pytest.mark.parametrize("flags", [[], ["--json"]], ids=["plain", "json"])
def test_output_does_not_depend_on_the_hash_seed(flags):
    """One process has one hash seed, so each seed needs its own process."""
    procs = [subprocess.Popen([sys.executable, demo.__file__, *flags],
                              env={**os.environ, "PYTHONHASHSEED": str(seed)},
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
             for seed in range(4)]
    results = [(*p.communicate(), p.returncode) for p in procs]
    for _, err, code in results:
        assert code == 0, err.decode(errors="replace")
    first = results[0][0]
    assert first
    for seed, (out, _, _) in enumerate(results):
        assert out == first, f"PYTHONHASHSEED={seed} prints different output from 0"


def test_recursive_splitter_rows(fx):
    """Exact, because these are the rows section 3 prints. A failure after a
    ``langchain-text-splitters`` bump means the splitter's chunks changed."""
    rw = next(r for r in fx["rewrites"] if r["task"] == "restructure")
    assert demo.recursive_strawman(rw) == [
        {"chunk_size": 300, "reembed": 15, "chunks": 18},
        {"chunk_size": 200, "reembed": 21, "chunks": 25},
        {"chunk_size": 120, "reembed": 35, "chunks": 39},
    ]


@pytest.mark.skipif(not os.path.exists(os.path.join(HERE, "capture_fixture.py")),
                    reason="capture_fixture.py is not in the public copy")
def test_capture_script_writes_this_fixture(fx, monkeypatch, tmp_path):
    """Everything but the capture date, so its text and the fixture's cannot drift."""
    monkeypatch.syspath_prepend(HERE)  # the import edits sys.path; this undoes it
    import capture_fixture as cap

    replies = {cap.LA.build_prompt(rw["task"], rw["before"]): rw["after"]
               for rw in fx["rewrites"]}

    async def frozen_reply(model, prompt):
        return replies[prompt]

    out = tmp_path / "fixture.json"
    monkeypatch.setattr(cap.PROV, "complete", frozen_reply)
    monkeypatch.setattr(cap, "FIXTURE", str(out))
    monkeypatch.setattr(sys, "argv", ["capture_fixture.py", "--model", fx["model"]])
    assert asyncio.run(cap.main()) == 0
    wrote = json.loads(out.read_text(encoding="utf-8"))
    assert {**wrote, "captured": fx["captured"]} == fx
