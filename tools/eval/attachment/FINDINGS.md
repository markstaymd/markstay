# Attachment-survival: findings
<!-- stay:s78biQbJ hash=sha256:56c16c3adf51 -->

Question: after an edit moves, splits, merges, edits, or deletes blocks, can a
tool re-attach each original `stay:` to the **correct** block, and does it refuse
to guess when it cannot? This is the question the resolution model in
`../../SPEC.md` (§9) rests on, and the one the marker-survival eval
(`../FINDINGS.md`) explicitly did not test: that eval proved the *id token*
survives an edit, not that it stays bound to the *right* block.
<!-- stay:uFmxSNwG hash=sha256:363642c6a59e -->

Method: a resolver implements the spec's evidence ladder, strongest first:
<!-- stay:Qpa2CO2f hash=sha256:cc9dc1673d1f -->

1. **marker** , the id's marker is still present -> trust it.
2. **hash** , no marker, but exactly one block's body hash matches -> content
   survived verbatim, just lost its marker.
3. **quote** , no marker and no hash hit -> fuzzy-recover via a W3C
   `TextQuoteSelector`-style match, committed only on a *clear* winner (over
   threshold AND beating the runner-up by a margin), else **DETACHED**.
<!-- stay:nVYXiMO5 hash=sha256:134a023d4118 -->

Marker parsing and hashing are reused from the reference linter
(`../../linter/markstay_lint.py`), not reimplemented. Edits are deterministic
block operators with exact ground truth, so every id is scored right or wrong
with no judge in the loop. The headline case strips all markers first (the
AI-regeneration failure mode), forcing recovery onto hash + quote alone. Harness:
`run_attach_eval.py`; raw results `results.{json,md}`; 118 self-test checks in
`test_attach.py` (covering CommonMark-tree attachment, SPEC.md §5.2, and the
experimental heading-path arms). Four harnesses named below are not in the public copy
of this directory: `measure_context.py` with `results_context.{json,md}`,
`audit_cross_section.py` with `results_crosssection{,_churn50}.{json,md}`,
`twin_corpus.py` and `item_eval.py`. Nor are the harnesses and raw results behind
findings 10 and 11.
<!-- stay:OHADOYsn hash=sha256:e411dd514061 -->

Two fixture sets: the marker-survival prose docs (lexically distinct blocks) and
an adversarial fixture (`fixtures/near_dups.md`) of near-duplicate blocks that
differ by a single token, the case where content-based recovery is dangerous.
<!-- stay:PBOGjniw hash=sha256:31b832545b61 -->

## What the data says
<!-- stay:K1dvEAUO hash=sha256:5bd080d64465 -->

**1. On normal prose, the resolution model works and is safe.** 180 stripped
cells across reorder / edit / heavy-paraphrase / split / merge / delete / insert
/ decoy / clone: **99% correct re-attachment, 0% false attachment.** The work
splits as hash 81% / quote 17% / detached 2%. (Was 98% / 16% / 3% before the §9
stored-context window landed; see finding 6.)
<!-- stay:8u2sysdW hash=sha256:2af00e58a1c6 -->

| Tier | share | what it recovers |
|------|------:|------------------|
| hash | 81% | body unchanged, just moved , exact and unambiguous |
| quote | 17% | body drifted (paraphrase, split, merge) , fuzzy |
| detached | 2% | deleted block or genuine ambiguity , correctly gave up |
<!-- stay:vjzvc7ym hash=sha256:032845ea2f5c -->

The hash tier is the workhorse and it is exact: every unchanged-but-relocated
block is recovered with certainty. Quote recovers drifted blocks and held up even
under aggressive synonym-swap paraphrase (scores 0.7-0.96), because a block
carries enough redundant text that you must change most of it before recovery
fails. Deletions resolve to DETACHED (correct), and an exact duplicated twin
(`clone`) is refused rather than coin-flipped , a safe *missed*, never a wrong.
<!-- stay:QDQrjAOu hash=sha256:f4f5adc4258d -->

**2. Near-duplicate blocks are the failure mode, and it is severe.** On the
adversarial fixture, even with the guard on: **90% recovery, 3% false attachment
(2 of 72).** Per edit (the v1.10 ladder; under v1.11's exclusive assignment the
two merge errors become two misses and `results.md` reads 0 of 72, in-sample,
see finding 9):
<!-- stay:oNnTs2lV hash=sha256:a4458f6c3ae1 -->

| Edit | recovery | false-attach rate |
|------|---------:|------------------:|
| merge | 75% | 25% |
| edit_in_place | 62% | 12% |
| heavy_paraphrase | 88% | 0% |
| others | 100% | 0% |
<!-- stay:KX9llPLf hash=sha256:bb873e718a24 -->

The mechanism: when blocks differ by one token (`ingest`/`persist`/`dispatch`,
`three`/`five`/`seven`), an edit to the *true* block, or a merge that dilutes it,
makes a **pristine twin** the higher-similarity match. The id then silently binds
to the wrong block. In the worst merge case two ids landed on a twin that already
held its own id, collapsing three references onto one wrong block with no error.
This is precisely the silent mis-attachment the spec's "surface, don't reattach"
rule names, and content recovery alone walks straight into it.
<!-- stay:Of2DKMqj hash=sha256:349255efe8c6 -->

**3. The margin guard is load-bearing but not sufficient.** Requiring a clear
winner (runner-up margin) on the adversarial fixture:
<!-- stay:8FFjJcVz hash=sha256:245ca3a97219 -->

| guard | recovery | false-attach |
|-------|---------:|-------------:|
| off (margin 0) | 93% | 8% (5 wrong) |
| on (margin 0.05) | 90% | 3% (2 wrong) |
<!-- stay:E2x77n3z hash=sha256:2bd1142cf87b -->

The guard halves false attachment by converting ambiguous picks into safe
DETACHED states, at the cost of some recall. It does not eliminate them: where an
edit makes a wrong twin a *confident* winner, the guard cannot tell. So the guard
is necessary but the quote tier still cannot be trusted as authoritative on
repetitive content.
<!-- stay:j0tgaGYX hash=sha256:de528f1dee77 -->

## Conclusions for the spec
<!-- stay:w8lRBlG0 hash=sha256:4b3be0704e7d -->

- **Identity resolution is sound on distinct prose; treat the quote tier as
  best-effort evidence, never authority.** The trustworthy signals are the
  surviving id token and the exact `hash`; `quote` only narrows candidates and
  must surface uncertainty. This re-justifies, from a second direction, the
  marker-survival eval's mandate: keep the id token alive via the **preservation
  contract**, because once it is gone, recovery on repetitive documents is not
  reliable.
- **The `hash` field earns its place.** It silently and exactly handles 81% of
  re-attachment (every moved-but-unchanged block) and never mis-attaches. The
  spec keeps hash as the primary post-marker tier and pins its normalization
  (`../../SPEC.md` §8), since the whole tier depends on two implementations
  agreeing on the bytes.
- **Quote recovery must default to DETACHED on a near-tie.** The margin guard is
  not optional; without it, false attachment roughly doubles. A quote match
  without a clear margin is an *outdated* marker, not a re-attachment.
- **Within-block text is not enough to disambiguate twins.** This sharpens open
  question #4 (quote/selector format): the prefix/suffix context is what has to
  break twin ambiguity, and the short context tested here does not. The spec's
  selector format should carry enough surrounding context (and likely structural
  position) to separate near-identical blocks, or accept that repetitive
  documents require the id marker to survive.
- **Repetitive documents (config references, API/retry tables, checklists) are
  the risk surface.** For these, content recovery should be considered
  insufficient on its own and the preservation contract treated as mandatory, not
  advisory.
<!-- stay:DnVs9GIt hash=sha256:32e1d70996d1 -->

## Does the context bonus ever decide anything? (2026-08)
<!-- stay:xcCbsnOS hash=sha256:adb8c837f78b -->

The bullet above says prefix/suffix context "is what has to break twin ambiguity,
and the short context tested here does not". That was an observation without a
measurement behind it. `measure_context.py` supplies the measurement, and
`results_context.md` is the output: every id that reaches the QUOTE tier is
resolved twice, once on the aggregate score the resolver uses and once on body
score alone, and the two are compared. The denominator is QUOTE opportunities,
not ids, because marker and hash resolutions never consult the selector.
<!-- stay:FIqSP9Oz hash=sha256:82766e22f13b -->

Across doc1, doc2 and `fixtures/near_dups.md`, all nine operators, markers
stripped and kept: **53 QUOTE opportunities out of 504 resolutions, of which
context changed an attachment decision on 6 (11.3%)**. That rate rose from 5
(9.4%) when the §9 stored-context window landed, which is the expected direction:
the bonus now reaches its full 0.05 instead of being starved by an unwindowed
neighbour, so it decides slightly more often. A further 4 differ only in
which block ranked first while both readings detach, three of them identical even
in the reported score; those are counted separately, because folding them into the
headline doubles the apparent rate for changes no consumer can observe.
<!-- stay:CQ0e5gVW hash=sha256:60410d559a88 -->

- **3 commits the bonus is solely responsible for, all correct.** Body-only
  scoring would have detached; the context recovered them.
- **3 recoveries the bonus prevented: 2 of them wrong, 1 correct.** This is the
  half nobody had looked at. The bonus can lift a *runner-up* more than the
  winner and destroy a margin, and on the near-duplicate fixture that is the guard
  doing its job (two false attachments stopped) at a cost of one genuine recovery
  on doc2.
- **4 where the winning block changed but the commit/detach outcome did not**,
  three of them at 1.0/1.0 where the clamp has flattened everything. Excluded from
  the headline: both readings detach, so nothing observable differs.
<!-- stay:txUSSaDC hash=sha256:262283bc256a -->

So the mechanism is live and, on this corpus, net positive: +3 correct
recoveries and 2 false attachments prevented, against 1 lost recovery. That
settles "is the §9 hazard live" as **yes**, and it settles the direction as
favourable.
<!-- stay:XDrHCIsi hash=sha256:46552ce2058d -->

Two reasons the bonus is weaker than §9 intends, both found while pinning this:
<!-- stay:GFQfRTYd hash=sha256:6fd85bf384c7 -->

1. `best_match` clamps each score to 1.0 before the guard, so for *structurally
   identical* blocks (the case §9 names the bonus for) the margin is always 0 and
   the pair always detaches. Removing the clamp from the guard changes **0 of 504**
   resolutions across these corpora. That is a statement about the cases tested,
   not a clean bill of health: the operators here never produce exact duplicate
   bodies with unequal context, which is the arrangement the change is *for*, and
   in the constructed case it turns a detach into a commit. Landing it wants a
   targeted exact-twin evaluation first.
2. ~~The stored prefix/suffix are the whole neighbour block~~ **Corrected, see
   finding 6.** Through v1.2 the stored prefix/suffix were the whole neighbour
   block rather than the 48 characters §9 specifies, while the candidate side
   *was* windowed to 48, so a perfectly preserved 185-character neighbour
   contributed 0.041 instead of 0.05. Unlike the clamp this was never a design
   choice: §9 states the limit outright.
<!-- stay:tIbrf5ka hash=sha256:9574b1557bce -->

**The two were coupled, and the window half has now landed, so the clamp can
finally be priced honestly.** The clamp change looked inert on realistic prose
*because of* the window defect: a 185-character neighbour contributed 0.041, never
enough to clear the margin, so the clamp never got the chance to act. Re-run in the
post-window world it is **still 0 of 252** here, which remains a statement about
what these operators produce rather than a clean bill of health, since none of them
places an exact twin far from its original. Where that arrangement does exist, in
the conformance corpus, the option flips `near-dup-margin-guard-detaches` from a
correct detach to a committed near-duplicate.
<!-- stay:IZKv4j07 hash=sha256:5942fa4f1ebc -->

The window is applied; the clamp change is not. They were separated because they are
different kinds of change. §9 states the 48-character limit outright, so storing the
whole neighbour was a nonconformance, owed a correction whatever the numbers said. §9
does not say where clamping happens, so either reading conforms, and moving the clamp is
a choice that has to earn its place. Lifting it in the guard costs the correct detach
above, so the clamp stays.
<!-- stay:5Xq44GTQ hash=sha256:4d8b57585fee -->

## 6. The stored-context window, corrected (2026-08)
<!-- stay:e04cqyAw hash=sha256:6d02e2aa5f89 -->

§9 limits a stored prefix/suffix to 48 characters of the neighbour on each side.
Every implementation through v1.2 stored the whole block and windowed only the
candidate side at match time, so the bonus was capped near `2*48/(len+48)`. All
four shared the asymmetry, which is why no cross-implementation check saw it. The
reference and all four implementations now window at build time, and window the
stored side at match time as well so a selector from a pre-fix tool is not
penalised for carrying more than §9 allows.
<!-- stay:Hrg9W7Sl hash=sha256:1fa23c448d2a -->

Every number in this file above was re-measured after the correction. What moved:
<!-- stay:wuLJoSSW hash=sha256:3e666468d677 -->

| Corpus | Before | After |
|--------|--------|-------|
| Realistic prose, stripped | 98% recovery, 0% false attachment | **99%**, 0% |
| Near-duplicate fixture, guard on | 89% recovery, 4% false attachment | **90%**, **3%** |
| Both, stripped-marker denominator | 95.6% recovery, 1.2% false attachment | **96.4%**, **0.8%** |
| Context decided an outcome | 5 of 53 QUOTE opportunities | **6 of 53** |
<!-- stay:k2zAGBnn hash=sha256:176cc7280d8a -->

`measure_context.py` keeps the `pre_fix_v1_2` variant so the correction's evidence
stays reproducible after the fact rather than only before it.
<!-- stay:0qsWYabO hash=sha256:178c0a552570 -->

**One result there is worth more than the improvement**, because it is why the
corpus grew an `anchors` category: a `nonconformant_producer` variant, storing
whole neighbour blocks against a conforming resolver, changes **0 of 252**
resolutions. With the match-time window in place a storage defect is invisible to
resolution, so asserting resolutions can never catch one. The corpus now asserts
what `build_anchors` emits.
<!-- stay:AljrpFzj hash=sha256:bc574285422e -->

## 7. Exact duplicates defeat the hash tier, not just the quote tier (2026-08)
<!-- stay:fl5PNSQf hash=sha256:79d12bf564d9 -->

Found while building `twin_corpus.py` to price the clamp options, and it is the more
serious of the two things that corpus turned up.
<!-- stay:4xq94bkb hash=sha256:2fdf4f0f6e17 -->

Take a marked block that has a verbatim copy somewhere else in the document, then
edit or delete the marked one. The copy is now the **unique** block whose body hash
matches the anchor, so §9.1's tier 2 commits to it at score 1.0 and the quote tier's
margin guard never runs. Two of the five twin cases resolve this way, identically
under every clamp option, which is why no amount of scoring work touches them.
<!-- stay:KX69M1Yx hash=sha256:26e8aeda803e -->

| Case | correct | got |
|------|---------|-----|
| marked block edited, verbatim copy elsewhere | the edited block | `hash` -> the copy |
| marked block deleted, verbatim copy elsewhere | detach | `hash` -> the copy |
<!-- stay:9WUbr88g hash=sha256:de1546aeaf76 -->

Tier 2 reads a unique hash hit as "this content survived verbatim and merely lost its
marker". That holds while bodies are unique. With duplicate content in the document
it fails, and it fails *confidently*: no margin, no ambiguity signal, score 1.0. The
`hash_ambiguity` mutation in `conformance/mutation_check.py` covers the case of
several hits; this is the case of exactly one hit that is not the original.
<!-- stay:o4fvFKpZ hash=sha256:bff2ab065e0d -->

Not fixed here. Recorded because it is a tier-2 question rather than a §9 scoring
question, and because the near-duplicate framing in finding 2 above understates it:
that finding is about *similar* blocks reaching the quote tier, and this is about
*identical* ones never getting there.
<!-- stay:3dlTKDne hash=sha256:00976211f25f -->

## 8. Section position as a third contextual signal (2026-08)
<!-- stay:Qeq9WEGE hash=sha256:e7144154c311 -->

This closes the open question finding 2 left behind, which asked whether the
selector format should carry "structural position" to separate near-identical
blocks. It was measured rather than argued: `heading_arms.py`, thirteen arms over
four corpora (`results_headingpath.{json,md}`), plus the same preference run on
the real-document audit at four heading-churn levels
(`audit_cross_section.py`, `results_crosssection{,_churn50}.{json,md}`).
<!-- stay:FjRIkt25 hash=sha256:6c0f0840896d -->

**Under the pre-registered decision rule, no arm shipped.** The rule asked for
zero false attachments on the multi-section fixture; the floor is four and no arm
reaches it. Everything below is exploratory reading after that gate failed, which
is a weaker kind of evidence and is labelled as such rather than swapped in for
the gate.
<!-- stay:dEyrOZfT hash=sha256:17faf5292e1c -->

**The gate could not have discriminated the thing it was pointed at.** Those four
false attachments are decided at the **hash** tier at score 1.0: a drifted block
whose pristine twin still carries the stored body, which is finding 7's problem
one tier above the one being measured. No quote-tier arm can move them, and the
incompatibility was visible before the arms ran. The axis is not
entirely inert, though, and the earlier draft of this finding was wrong to say so:
lifting the **clamp** takes the count from four to five, and that fifth is a
quote-tier commit. So the false-attach axis discriminates the clamp and not the
heading path.
<!-- stay:bclrYe4L hash=sha256:2cdb56962517 -->

### What the arms measured
<!-- stay:hhut2bkJ hash=sha256:2b06bc16316c -->

On the fixture, a preference for candidates whose enclosing heading path matches
the stored one, expressed as a penalty on mismatched candidates with the clamp
kept (`D12c`), lifts recovery from **73.5% to 80.5%** over the thirteen
pre-registered operators (`73.6% -> 80.6%` including `cross_section_move_edit`,
which was added mid-experiment and is broken out for that reason). False
attachment stays at the control's four events, no case the shipped resolver
recovered is lost, and all three negative controls are bit-identical.
<!-- stay:99SD9GwH hash=sha256:49b3ce8b4065 -->

| corpus | control | `D12c` |
|--------|---------|--------|
| cross-section fixture, 13 pre-registered operators (n=572) | 73.5% / 0.7% | **80.5% / 0.7%** |
| the same plus the post-hoc operator (n=616) | 73.6% / 0.6% | 80.6% / 0.6% |
| near_dups, single-section control (n=72) | 90.1% / 2.8% | identical |
| distinct prose, regression guard (n=180) | 98.9% / 0% | identical |
| no headings, empty-path guard (n=81) | 98.8% / 0% | identical |
<!-- stay:0NfTxIxc hash=sha256:b9c346cd8715 -->

**Read that as a ceiling on an engineered corpus, not as an expected effect.**
The fixture was authored for this experiment around cross-section twins, so it
rewards the signal by construction; and its n is 44 blocks put through fourteen
operators rather than 616 independent trials, so the Clopper-Pearson intervals in
the artifact treat correlated repetitions as independent and are too narrow.
<!-- stay:lWbpR0LC hash=sha256:e52ec7a7e383 -->

### The real-document run is what makes the answer conditional
<!-- stay:O67rTCqA hash=sha256:c6ad6d400fdc -->

The same arm on ~220 of this repo's documents, ~5,700 anchors, each block drifted
in turn (append drift; the other two drifts agree on direction):
<!-- stay:HIIBqwdR hash=sha256:03751160b101 -->

| heading churn | 0% | 25% | 50% | 100% |
|---|---|---|---|---|
| A (shipped) | 93.5% / 1.27% | 93.5% / 1.27% | 93.5% / 1.27% | 93.5% / 1.27% |
| B12c (bonus, clamp kept) | 93.7% / **0.63%** | 93.7% / 0.75% | 93.7% / 0.94% | 93.5% / 1.27% |
| D12c (penalty, clamp kept) | **95.2%** / 1.22% | 94.8% / 1.39% | 94.4% / 1.58% | 93.9% / **1.72%** |
<!-- stay:nXQnNzO5 hash=sha256:14c6d6e47848 -->

**Neither form dominates, and their floors are opposite.** At full churn no path
matches: the bonus then adds nothing to anybody and degrades to the shipped
resolver exactly, while the penalty subtracts from *everybody*, which cancels the
clamp and degrades to the clamp-lifted control **A'** and its worse precision.
So the bonus buys precision at flat recovery with a floor that cannot regress,
and the penalty buys recovery at a precision cost that grows with churn. The
fixture cannot see this, because its twins are byte-identical and the clamp makes
the bonus inert there. Which one is right depends on how much an editor renames
headings, which is a property of the documents, not of the design.
<!-- stay:vCmuxRrT hash=sha256:910bfb036cdc -->

### Two results that are about method
<!-- stay:q1QV3MMn hash=sha256:68933b332b5b -->

**A bonus and a penalty are not the same experiment.** Ungated they differ by a
constant and rank identically, and the constant lands twice, because `best_match`
clamps the best and runner-up individually to 1.0 before the margin test. On a
document where *every* candidate matches, a bonus is therefore not inert: it
pushes both into the ceiling, collapses the margin and detaches. Measured on
`near_dups`, a 0.12 bonus takes recovery from 90.1% to 83.1% while carrying no
information at all; the penalty moves nothing. (The gated arms shipped here are
not a pure constant apart, since the gate is evaluated per candidate: where one
candidate clears the threshold and another does not, the two forms also differ in
ranking.) A penalty additionally cannot lift a weak body match over the commit
threshold, so the 0.5 bar stays a body-score bar.
<!-- stay:4O2AnJd4 hash=sha256:4007c53a90b1 -->

**A hard filter fails a guarantee, and pricing it needed a new operator.**
`cross_section_move` cannot see the cost, because a block that moves with its
text intact is recovered at the **hash** tier and the quote tier never runs.
`cross_section_move_edit` (moved *and* drifted, deliberately the least twin-like
block in the document) reaches tier 3, and there the filter detaches a block the
shipped resolver recovers at 0.913, which is what `SPEC.md` §2.2 requires to
survive. That single case is a constructed counterexample rather than a rate, and
it is not the filter's only loss: on the same corpus it also loses two
`heavy_paraphrase` recoveries, which are drift in place and have nothing to do
with §2.2. The real-document run is the stronger evidence, and it is brutal:
recovery **97.7% -> 72.7% -> 45.4% -> 0%** as heading churn goes 0 -> 25 -> 50 ->
100%, because a filter has no candidates left when the stored path stops
matching.
<!-- stay:BTMjf6bY hash=sha256:86cf0f1287f9 -->

### Verdict
<!-- stay:2OXYEeXH hash=sha256:54a9c2fe6285 -->

Two statements, kept apart because only the first is a result.
<!-- stay:28gMOtq0 hash=sha256:8a612f526c80 -->

**What the experiment shows.** Section position is real recovery evidence on
cross-section twins, `D12c` is the safest formulation tested, and its calibration
is not established: 0.12 was borrowed from revdown, the penalty form was selected
post hoc on the corpus that reports its gain, and on real documents it trades
precision for recall in a way that worsens as headings churn. There is a second
credible design (`B12c`) with the opposite trade and a floor that cannot regress.
<!-- stay:aWUln2dV hash=sha256:91f13bca6dc9 -->

**What the project decided, which the data neither proves nor refutes.** Not
proposed for the spec. The cost is a normative field, a derivation four
implementations must agree on bit for bit (that derivation alone took four
corrections an outside review found), and a spec version; the benefit accrues to
a consumer who has this failure, and there is none. The flag stays experimental
and canonical-Python-only, with the numbers recorded so the question is reopened
from evidence rather than from intuition.
<!-- stay:t12XE56K hash=sha256:673db23cd508 -->

## 9. Block-tier exclusivity and the duplicated id (2026-10)
<!-- stay:OsfLuMIN hash=sha256:2f683483da95 -->

Findings 7 and 8 left one mechanism standing: on the only corpus here with
duplicate content, every false attachment comes from §9.1 resolving each stay on
its own. §9.2 already forbids that for child blocks. A tier is evaluated for every
stay before any commit, a block claimed by a stronger tier leaves the pool, a block
two stays reach at the same tier goes to neither, and the hash tiers require the
hash to have been unique when it was recorded. `excl_arms.py` applies those rules
to blocks as opt-in arms and runs them over the existing corpora
(`results_exclusivity.{json,md}`). It also prices a gap §9.1 does not mention at
all: what tier 1 does when one id's marker sits on two blocks.
<!-- stay:6a7T0TZQ hash=sha256:48e56cde9ab9 -->

The arms: `t2` makes tier 2 exclusive with historical uniqueness, `t23` makes
tiers 2 and 3 exclusive, `t23m` and `t23d` add a merge exemption (below), and
`absent`, `carriers` and `detach` are three tier-1 rules for a duplicated id. The
control is `ladder_v110.py`, the v1.10 ladder frozen so these numbers do not move
with `resolver.py`. With every flag off the arm resolver returns exactly what it
returns, field for field and candidates included. The tests check that over every
corpus document and operator, markers stripped and kept, fully, half stamped and
partly marked. A second threshold
and margin (0.4 and 0.1) run fully stamped with markers stripped only, and §5.2
segmentation runs over five operators, fully stamped, at the default threshold and
margin. Each arm therefore differs from the control by its rule and nothing else,
on the inputs those tests cross.
<!-- stay:XjuX72KW hash=sha256:0d86282772cc -->

**Exclusivity removes every block misattachment in the closed world, for two
recoveries.** Markers stripped, every block stamped, the existing operators over
all three corpora, 868 resolutions, 95% Clopper-Pearson intervals:
<!-- stay:SMmLlten hash=sha256:2053767a7391 -->

| Arm | correct | missed | misattached | misattach rate |
|---|--:|--:|--:|---|
| shipped ladder | 692 | 165 | 6 | 0.7% [0.3, 1.5] |
| `t2`, tier 2 exclusive | 691 | 168 | 4 | 0.5% [0.1, 1.2] |
| `t23`, tiers 2 and 3 exclusive | 690 | 173 | 0 | 0.0% [0.0, 0.4] |
| `t23m`, plus containment exemption | 699 | 162 | 2 | 0.2% [0.0, 0.8] |
| `t23d`, plus disjoint exemption (post hoc) | 698 | 165 | 0 | 0.0% [0.0, 0.4] |
| `t23dk`, t23d with claimed rivals kept (post hoc) | 690 | 173 | 0 | 0.0% [0.0, 0.4] |
<!-- stay:YLeVdRmA hash=sha256:42fd13fab988 -->

The control's six are two ids collapsed onto one surviving rollback block by
`edit_in_place`, two collapsed onto one surviving `### Access` heading by
`heading_rename` (finding 7's many-to-one shape, both at tier 2), and two
`near_dups` merge ids sent to a sibling at tier 3. Tier 2 exclusivity alone fixes
the first pair only. The heading pair stops committing at tier 2 and then commits
to the same wrong heading at tier 3, so tier 3 has to be exclusive as well. The
intervals assume independent trials and these are not (a handful of documents put
through every operator), so read them as a floor on uncertainty, as in finding 8.
<!-- stay:7IC21qkS hash=sha256:c67c4dc72b8c -->

**The cost is merges, and historical uniqueness takes the true owner down with
the impostors.** §5 lets a merged block carry both ids, but under `t23` two ids
reaching one merged block are a contest and both detach. That loses five
recoveries the ladder makes: both merged ids in each distinct-prose document and
one on the cross-section fixture. It also loses the id whose rollback block or
heading was the unchanged one of the three twins, because a hash recorded three
times commits for none of them. Five `edit_in_place` recoveries that `t23` gains,
where a claimed twin no longer splits the margin, offset most of it.
<!-- stay:m35W2tIx hash=sha256:eb76004cfe4b -->

**The containment exemption fails on identical twins, and requiring disjoint
text fixes it on these corpora.** The prototype's proposal was to commit every
contender when each one's quote sits verbatim inside the block. That is `t23m`,
and it brings back the heading collapse, because two byte-identical twins are each
contained in their one surviving copy. `t23d` requires the quotes to occupy
different places in the block, so identical twins need two copies of their text.
The check is a search over subsets of the contenders that takes, for each
subset, the earliest end at which all its quotes fit without overlapping (the
README states it exactly). Contender order matters to a greedy first match, which
can miss a placement that exists: quotes `abcd` and `bcde` fit `abcdef abcd` only
if `abcd` takes its second occurrence. With every marker stripped it keeps every merge (merge goes from 58 correct and 2 misattached
under the ladder to 61 and 0) and keeps zero misattachments. It was defined after
`t23m` had run, against the case `t23m` lost, so it is a candidate rule, not
neutral evidence for one.
<!-- stay:sLfg7NIz hash=sha256:357c1408730a -->

**Exclusivity can create a misattachment by removing a rival.** The shipped ladder
sometimes detaches correctly only because a wrong candidate tied with another wrong
candidate. Claim those candidates for their own stays and the weaker wrong one is
left alone above the threshold. That happens three times: `replace_related` twice
(the replacement keeps half its words, and the near-duplicate siblings that used
to outscore it are claimed) and once in the half-stamped run below (a deleted
`## Ingest` heading detaches under the ladder because `## Persist` and
`## Dispatch` tie, both are claimed, and the unstamped `## Staging` commits at
0.65). Each is the item-level cascade from the README's prototype history seen
from the other side: there, resolving in isolation let an edit remove the rival;
here, exclusive assignment does. The commit threshold of 0.5 is what lets a short
heading through once its rivals are gone.
<!-- stay:JurhNRNE hash=sha256:5ff310fcca8e -->

`t23dk` closes that path. A block claimed at a stronger tier still cannot be a
target, but it stays in the ranking as the runner-up, so claiming a rival never
opens a margin that the unclaimed document did not have. Compared case by case
with the control, `t23dk` introduces no misattachment in any of the four runs
(closed and half-stamped, existing and identity-boundary operators). It fixes the
control's six, the `swap_edit` one, and five of six in the half-stamped run. It
pays with recall. With every marker stripped it keeps every merge the ladder
recovers and turns the ladder's
two wrong merge ids into detaches, but it loses the three merge recoveries `t23d`
adds (merge is 58 correct and 0 misattached under `t23dk`, 61 and 0 under `t23d`).
It also gives up the five `edit_in_place` recoveries `t23` gained, because those
came from removing a claimed twin, which is the same mechanism. It loses two
recoveries against the control (the unchanged owner of each thrice-recorded hash)
and gains none: 690 correct to `t23d`'s 698.
<!-- stay:chWRtiMS hash=sha256:5d0743eed0ab -->

**Identity-boundary operators.** `replace` (unrelated text in the slot) detaches
correctly under every arm, 4 of 4. `swap_edit` gains one recovery under exclusivity.
The ladder's 19 misattachments over these 1080 resolutions are 16 `copy_*`
cases with the original edited and its verbatim copy unmarked, which is finding 7
again: the copy is the unique hash hit, every arm here commits to it, and
historical uniqueness cannot help because the hash was unique when recorded. The
other three are `replace_related` twice and `swap_edit` once.
<!-- stay:ekPlbV03 hash=sha256:3cfe3c7ee135 -->

**Half-stamped documents.** With only every other block stamped, the shipped
ladder returns exactly what it returns fully stamped, because it resolves each
anchor independently and stripping a marker does not remove its block. Only the
exclusive arms move: `t23` keeps 2 misattachments of 868 (one `near_dups` merge it
did not fix and the `## Staging` case above) against the control's 6, and `t23dk`
keeps only that merge id. Exclusivity
needs the competing blocks to have stays of their own, which a partly stamped
document does not give it.
<!-- stay:3lUvYf4o hash=sha256:8dcd4a5e3cbc -->

**A pasted copy that keeps the marker.** §7 says a copy mints a new stay, so the
id belongs to the original. Markers kept, the second marked paragraph pasted above
or below the original or at either end of the document, 16 cases per variant over
four documents. Cells are correct / missed / wrong for the copied id; every other
id resolves correctly at tier 1 under every rule.
<!-- stay:yrCAYdZh hash=sha256:32c84749af2f -->

| Paste | shipped (first wins) | detach | absent | carriers |
|---|---|---|---|---|
| verbatim | 8 / 0 / 8 | 0 / 16 / 0 | 0 / 16 / 0 | 0 / 16 / 0 |
| copy then edited | 8 / 0 / 8 | 0 / 16 / 0 | 16 / 0 / 0 | 16 / 0 / 0 |
| original then edited | 8 / 0 / 8 | 0 / 16 / 0 | 0 / 0 / 16 | 0 / 0 / 16 |
<!-- stay:Ot4aHsRI hash=sha256:505c71371336 -->

The shipped rule is position: a copy pasted anywhere earlier in the document takes
the id at tier 1 with confidence 1.0, and `lint_diff`'s `DUPLICATED_ID` is the only
signal. Both rules that look at content fix the copy-above case, refuse the
verbatim one, and keep an edited copy off the id. Neither can survive an edited
original, because the copy is then the block whose body matches what was stored.
They also turn the eight edited-original cases the shipped rule got right by
position into wrong answers. A verbatim copy far from its original is not rescued
by context either: both bodies score 1.0 before the context bonus and the clamp
holds them tied, so the margin never opens.
<!-- stay:CfsaX3mx hash=sha256:7c6da4737377 -->

`absent` and `carriers` agree on all 48 cases because every case keeps at least
one carrier verbatim. Either one carrier is the unique hash match, which both rules
find, or both carriers are exact matches and tie, which both rules detach. So the
agreement says nothing about a case where every carrier has drifted, and none of
the 48 is that case. A separate test vector in `test_excl_arms.py` is: both
carriers drift and an unmarked verbatim copy sits elsewhere. There `absent`
attaches the id to that unmarked block by hash, while `carriers` stays among the
blocks that carry the id and picks the closer one by quote. `carriers` cannot
attach the id to a block that does not carry it, and `absent` can.
<!-- stay:f1re23un hash=sha256:380544a090ac -->

**Partly marked, the run that was missing.** Every block-tier table above strips all
markers from the blocks it scores, so tiers 2 and 3 never meet a block claimed at tier 1;
the copy table keeps markers but scores only the copied id.
This run keeps every anchor and leaves a marker on every other id, once for each
parity, with all fourteen operators on all three corpora. **It is not blind.** Its
stop rule, that the chosen form introduces no misattachment against the control,
was written after a probe of this same sweep had shown zero, so it shows the probe
reproduces in committed code and is not an independent test of the rule. Section
operators leave a corpus without sections unchanged, which accounts for 280 of the
2016 resolutions, all correct under every arm.
<!-- stay:1E2BekJx hash=sha256:cbde8cee09d2 -->

| Arm | correct | missed | misattached | misattach rate |
|---|--:|--:|--:|---|
| shipped ladder | 1835 | 165 | 6 | 0.3% [0.1, 0.6] |
| `t23dk+carriers`, the chosen form | 1829 | 177 | 0 | 0.0% [0.0, 0.2] |
<!-- stay:BD17FirU hash=sha256:7be8d48cd684 -->

The chosen form fixes the control's six and introduces none. It loses six recoveries,
and they are the correction to this finding: "keeps every merge" holds only with every
marker stripped, which this finding first said without the qualifier.
<!-- stay:LkLZ5CKG hash=sha256:0be8b23cebc5 -->

**A merge with one surviving marker loses the other id.** Five of the six are this
shape. §5 lets a merged block carry both ids, but the exemption compares tier-3
contenders only. If one id keeps its marker on the merged block, that block is claimed
at tier 1, and the other id has no target and no contest to be exempted from, so it goes
from `quote` to `detached: unmatched`. The sixth is the unchanged owner of a hash
recorded three times under `edit_in_place`, the same case the stripped run loses.
<!-- stay:DVrTZi85 hash=sha256:bddadc84ded0 -->

**A block carrying two stays loses both when its markers go.** §5 says more than one
marker may bind to one block. Two anchors from one block record one hash twice, so tier 2
commits to neither, tier 3 makes them contenders, and one copy of the text cannot hold two
identical quotes. The ladder gives `hash` for both, the chosen form `detached: contested`
for both. The anchor format cannot tell these two anchors from two twins, so this has no
one-line exemption. It is rare: across the 674 stamped blocks of `SPEC.md`
and four other project documents before this run, one block carries two stays, and it is a
quoted example in `SPEC.md`.
<!-- stay:8h42zVfB hash=sha256:1d54be0d6b85 -->

Both shapes fail closed, to a detach, which §10 calls a correct outcome, and both stay as
the rule has them. Fixing either means a new exemption on a post-hoc rule. `test_excl_arms.py`
pins each one.
<!-- stay:yth90De9 hash=sha256:c3d745567679 -->

**Tier 2's claimed filter has one shape behind it.** Removing the filter from the chosen
form changes 0 of the 2016 resolutions above. `edit_into_twin` rewrites one marked paragraph
into another's exact text, each keeping its own id, and there the filter changes 4 of 144:
the stripped id's hash names two blocks, one is claimed at tier 1, and the filter turns a
detach into the correct block. No misattachment results. The operator was built to reach the
filter, so this shows the path runs and says nothing about how often the shape occurs. Beyond
that one shape the filter has no corpus behind it.
<!-- stay:Zu2rew4R hash=sha256:25f431939165 -->

**Tier 1's commit by quote among carriers has two vectors behind it and no sweep.** It
needs an id on two carriers, neither still hashing to the stored hash. The
differential sweeps that checked the ports never build that: 0 of their 54,000
resolutions carry an id twice, and the repeated-id sweep (3,240) strips every marker.
`marker-duplicated-both-carriers-drifted-quote-chooses-among-carriers-only` and
`repeated-id-resolves-the-last-anchor-read-among-its-carriers` in
`conformance/spec/resolve.json` reach the commit; beyond those two shapes it has no
corpus behind it.
<!-- stay:DmF0239i hash=sha256:566a1546ae96 -->

**The copy operators, outside that run.** A `copy_*` operator pastes the marker too, so one
parity has the copied id on two blocks and tier 1's carriers rule decides it. Over those 2160
resolutions the chosen form introduces eight misattachments, all tier-1 decisions on
`copy_below_edit_original` and `copy_end_edit_original`. They are the eight edited-original
cases in the copy table above, where the shipped rule was right by position and the id now
goes to the verbatim copy, and a test holds the two lists equal. `t23dk` alone, which keeps
the shipped tier 1, introduces none.
<!-- stay:FzTJwdMw hash=sha256:63b6941eae0f -->

**What was chosen, and what stays open.** The form taken for §9.1 is `t23dk` at
tiers 2 and 3 with `carriers` at tier 1: exclusive assignment with historical
uniqueness, a merge exemption for quotes at disjoint places, claimed blocks kept
as margin rivals, and a duplicated id resolved only among its carriers. At tiers 2
and 3 it trades eight recoveries against `t23d` for never creating a misattachment
the ladder did not make; tier 1's carriers rule does create some, as the copy cases
show. The disjoint exemption and the kept rivals are both post hoc on
three synthetic corpora, so conformance vectors and a second implementation have
to confirm that the rules reproduce exactly. `carriers` keeps a known failure: when
the original is edited after a paste, the copy is the carrier whose body matches
what was stored, and the id goes to it. No content rule can tell that case from an
edited copy, because only the paste itself knows which block came first, and
`lint_diff` reports `DUPLICATED_ID` either way. The arm `t23dk+carriers` runs the
whole chosen form: with markers stripped it equals `t23dk`, and in the copy table it
equals `carriers`. §9.2's child tiers keep removing claimed candidates: the same
kept-rivals rule, applied to scratch copies of both child resolvers and run on
`item_eval.py`'s matrix, scores 284 correct, 16 missed and 0 false of 324, against
285, 15 and 0 for the shipped child rule. The two were to be aligned only if recall held
and false attachment stayed 0, and recall fell: under in-place edits a claimed
near-duplicate sibling can outscore the edited true item, and the margin fails. So the block
and child tiers differ on purpose. That probe is not in this tree.
<!-- stay:MH6NNLYV hash=sha256:61d9cc31ef32 -->

## 10. A line map plus literal anchor text, without identity (2026-12)
<!-- stay:cALjT01Q hash=sha256:e613525ef80c -->

Review tools that carry comments across a rewrite often store no block id. They keep the
previous text, map old lines to new ones with a line diff, accept the mapped lines when
they match or resemble the commented text, and otherwise search the file for that text
verbatim. A comment they cannot place is flagged, which counts here as detached. This
section scores that mechanism against the shipped ladder with markers stripped, on the
same edits. The scoring rules were fixed before the first run.
<!-- stay:cPeiLy7O hash=sha256:6bb83db039a6 -->

| corpus | ladder: recovery / misplaced | line map: recovery / misplaced |
|---|---|---|
| near_dups, nine operators (n=72) | 90.1% / 0 | 98.6% / 0 |
| distinct prose, nine operators (n=180) | 98.9% / 0 | 97.2% / 0 |
| near_dups, paragraph deleted above a near-twin (n=3) | - / 0 | - / 0 |
| near_dups, block edited while a twin takes its old text (n=8) | 0% / **8** | 62.5% / **3** |
| multi-section fixture, each block deleted (n=44) | - / 0 | - / **13** |
| multi-section fixture, block edited while a twin takes its old text (n=46) | 0% / **46** | 100% / 0 |
<!-- stay:pTDVRtSy hash=sha256:af066d2e07a7 -->

**Each fails where the other holds.** The line map has position, so it keeps a block whose
old wording now sits on a twin, where the ladder's stored hash names the twin alone and
commits to it (finding 7, reached by an edit). It has no notion of ambiguity, so deleting a
block that has a verbatim copy elsewhere moves the comment to the copy: 11 of the 13. There
the ladder's hash tier refuses, because more than one stay recorded that hash, and the
quote tier then detaches, on the margin in 9 and as contested in 2.
<!-- stay:nNfoXyMF hash=sha256:99061eb19fe4 -->

**A near-twin below a deleted one-line paragraph does not attract the comment** in the 3
cases tested, though a first reading of the algorithm had suggested it would. The
deleted line maps to the blank line after it, and a blank line matches nothing. Two
shapes get past that. The other 2 of the 13 are two-line paragraphs that share their
second line with the near-twin above, and the comment moves there. The ladder detaches
both as unmatched: the near-twins are claimed by their own stays, and no unclaimed block
is close. And in a probe added after the first result, deleting a list item above a
near-twin item, with no blank line between, moves it in 3 of 3.
<!-- stay:cYyaD6pn hash=sha256:0ef3f5c7d89e -->

The line map is given the whole previous document, where a stay stores a hash and a
quote. These are repeated edits to a few documents, so the counts show which shapes fail
and not how often. With the marker present, §9.1 settles the id before any of this applies.
<!-- stay:CMmylHrz hash=sha256:f7097e7e0b05 -->

## Limitations and next
<!-- stay:bDKGV1Dh hash=sha256:5a77eea2831c -->

- Edits are deterministic so ground truth is exact; this measures the *resolution
  algorithm's* behavior, not real LLM paraphrase at very low similarity. The
  synthetic "heavy" paraphrase still kept ~0.7 text similarity. **Follow-up built**
  (`llm/`): an LLM-driven variant with real rewrites down to 0.3-0.5 similarity,
  ground truth from the linter's `lint_diff` over preserved markers. Result: recovery
  degrades gracefully (100% at high similarity to 36% at 0.3-0.5) while false
  attachment stays ~0% across all bands, the §9 commit rule converts lost recall
  into safe detaches, so v1 §9 holds. See `llm/FINDINGS.md`.
- Granularity is the linter's blank-line block model (whole list, whole table,
  whole fence). Row-level and nested-block attachment (the deferred v1 items) are
  not exercised.
- The quote matcher is `difflib` ratio plus exact-containment and a small
  prefix/suffix bonus. A production resolver would likely use the W3C selector
  trio with tuned context lengths; the threshold/margin numbers here are
  illustrative of the trade-off, not a recommended constant.
- The near-duplicate residual above is the open failure mode, and on the fixtures
  it is measured on it is **entirely within-section**: `near_dups.md` contains no
  cross-section twins at all, so no structural signal can reduce that number by a
  single case (finding 8). Real documents are the other way round: sampled here,
  52% to 90% of confusions have an offender in another section.
<!-- stay:o2BIoqkh hash=sha256:abe768bdf2a8 -->

## 11. A block diff of two versions, without identity (2026-12)
<!-- stay:1aJt5gRo hash=sha256:2b8be43db723 -->

A document diff answers a question close to this eval's: given the old version and the
new one, which old block became which new one. The one scored here parses both versions,
matches equal blocks in order, and inside each gap pairs an old block with a new one of
the same kind that shares enough words. It stores nothing. The table sets it beside the
shipped ladder with markers stripped, on the same edits, with the claims fixed before the
first run. The diff is a released tool, run through its own command.
<!-- stay:qy4blYvt hash=sha256:1b2737455e38 -->

| corpus and edit | ladder: recovery / misplaced | block diff: recovery / misplaced |
|---|---|---|
| near_dups, eight operators that keep order (n=64) | 88.9% / 0 | 98.4% / 0 |
| distinct prose, the same eight (n=160) | 98.7% / 0 | 98.7% / 0 |
| multi-section fixture, the ten that keep order (n=440) | 72.6% / 0 | 99.5% / 0 |
| near_dups, `reorder` (n=8) | 100% / 0 | 12.5% / 0 |
| distinct prose, `reorder` (n=20) | 100% / 0 | 10.0% / 0 |
| multi-section fixture, `reorder` (n=44) | 75.0% / 0 | 2.3% / **4** |
| near_dups and multi-section, block edited while a twin takes its old text (n=54) | 0% / **54** | 77.8% / **12** |
| all three, each block deleted (n=72) | - / 0 | - / 0 |
| all three, each paragraph replaced by an unrelated one (n=46) | - / **1** | - / **46** |
<!-- stay:11uomSaq hash=sha256:04764bdf8ec1 -->

**For edits that leave blocks in order, a diff that holds both versions beats the
ladder, or ties it on distinct prose.** The difference is repeated text. The ladder
detaches a block whose near-twin fits as well, and order settles which twin is which. A
tool that always has the previous version, and whose documents are edited in place, gets
more from the diff than from a stripped stay's hash and quote.
<!-- stay:z1VsMX86 hash=sha256:0b474a1f8980 -->

**It fails on the two things a stay exists for.** A block that moves comes back as a
deletion and an insertion: all 6 blocks the section operators move are lost, and the
ladder keeps all 6. A paragraph replaced by an unrelated one is reported as that paragraph
edited, 46 times in 46, because one old and one new paragraph in a gap are a pair whatever
they say. Under §2.2 the replacement earns a new stay. The first failure is visible in the
output and the second is not.
<!-- stay:IaWYHABH hash=sha256:62b7f7c1206d -->

**The ladder's 1 of 46 is its own.** In doc2 an unrelated sentence scores 0.43 on its text
and 0.10 from unchanged neighbours, over the 0.5 threshold. With a second replacement
sentence it misplaces none of 46. A replacement in the same slot keeps both neighbours, so
it collects the whole context bonus, and none of the nine operators the bonus was priced
on above makes that edit.
<!-- stay:0d8sl2wn hash=sha256:e561992bf600 -->

Two of the four claims fail. One is that the ladder misplaces no replacement. The other is
that the diff misplaces a near-twin in the `reorder` of near_dups: that edit leaves it no
gap to do it in. Swapping and editing two near-twin neighbours, a case added after the
first run, makes it misplace both. The same limits as finding 10 apply: few documents,
one edit per case, and no marker present.
<!-- stay:NMvJKsp8 hash=sha256:d1eb511a6ba2 -->
