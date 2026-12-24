# markstay reference tooling

Runnable code behind the [reference linter](https://markstay.org/linter/) and
[evaluation](https://markstay.org/evaluation/) pages. Everything here is reference
tooling that backs the [specification](https://markstay.org/spec/) with measurements
and a deterministic checker, not a production library.

## Layout

```
tools/
  linter/                  reference well-formedness + regeneration-diff checker
  eval/                    marker-survival eval (does the id token survive LLM editing?)
    attachment/            attachment-survival eval (does it stay on the RIGHT block?)
    render/                render-survival matrix (does it survive a foreign formatter/renderer/sanitizer?)
  adopt/                   adoption surface: preservation-instruction helper +
                           installable pre-commit hook (packages the two mitigations)
```

The two evals are split across `eval/` and `eval/attachment/` because they answer
different questions and the second builds on the first. `eval/` (root) is the
marker-survival study; `eval/attachment/` is the attachment-survival study, which
reuses the linter's parser and hash via a relative import (`../../linter`), so the
directory layout is load-bearing, keep `linter/` a sibling of `eval/`.

## linter/

Dependency-free (Python standard library only), no network, no credentials. Checks
a single document for malformed / orphan / duplicate-id / hash-drift markers, and
runs a before->after regeneration diff that flags dropped, duplicated, or relocated
ids with a non-zero exit, so it can gate a git hook or an agent's post-edit step.

```bash
cd linter
pip install markdown-it-py                  # test_lint.py needs it for the CommonMark tests
python3 test_lint.py                       # 156/156 self-tests (121/156 without markdown-it-py)
python3 markstay_lint.py examples/annotated.md        # clean, exits 0
python3 markstay_lint.py --before examples/annotated.md examples/regenerated.md
```

The last command exits 1 on purpose: `regenerated.md` is a bad rewrite that drops three
ids and duplicates one, so the diff reports 4 errors.

## eval/ , marker-survival

Measures whether a marker survives when an LLM rewrites the document, across 8
syntaxes x 4 tasks x 5 models (3 vendor families), naive vs instructed. Findings: `eval/FINDINGS.md`;
raw data: `eval/results.{json,md}`. Needs API keys to re-run (set
`MARKSTAY_EVAL_API_KEY` for the Anthropic models, `OPENAI_API_KEY` for OpenAI,
`MOONSHOT_API_KEY` for Kimi); the committed results reproduce the published numbers
without re-running.

```bash
cd eval
python3 run_eval.py --models haiku,gpt4o-mini          # full matrix for those models
python3 run_eval.py --models haiku --smoke             # one cell per model
```

## eval/attachment/ , attachment-survival

Deterministic, no credentials. Asks the harder question: after an edit moves /
splits / merges / edits / deletes blocks, does the marker->hash->quote resolver
re-attach each id to the *correct* block, and does it refuse to guess when it
cannot? Ground truth is exact (deterministic edit operators), so there is no judge
in the loop. Findings: `eval/attachment/FINDINGS.md`; raw data:
`eval/attachment/results.{json,md}`.

```bash
cd eval/attachment
pip install markdown-it-py                  # test_attach.py needs it for the CommonMark checks
python3 test_attach.py                      # 118/118 checks
python3 run_attach_eval.py                  # regenerates results.{json,md}
```

## eval/render/ , render-survival matrix

Offline, no credentials. Backs the [compatibility page](https://markstay.org/compat/).
Asks the third question: does the marker survive a *foreign* tool, a formatter that
reflows the doc (md -> md), a renderer that emits HTML (md -> HTML), or an HTML
sanitizer over the `rehype-stay` `id=` emit? Two axes, two oracles: the round-trip
axis reuses the reference linter's regeneration diff (a hash drift on reflow is
expected, not a failure); the render axis inspects visibility and comment retention.
The classifier is proven on hand-labelled cases before the matrix is trusted. Findings:
`eval/render/FINDINGS.md`; matrix: `eval/render/MATRIX.md`; pinned tool versions:
`eval/render/versions.json`.

Setup needs `mdformat` + `cmarkgfm` (Python) and the pinned JS renderers
(`cd js && npm install`); `prettier` is expected on `PATH`, and two pinned pandoc
releases are unpacked as `eval/render/README.md` § Setup describes. The measurement
itself is offline.

```bash
cd eval/render
python3 test_render.py                      # classifier self-tests and the partial-run check
python3 run.py --pandoc-dir "$DIR"          # regenerates MATRIX.md + results.json
```

## adopt/ , adoption surface

Packages the two mandatory mitigations into something a repo installs. No network,
no credentials; the hook path is dependency-free (CommonMark mode is the one opt-in
extra).

- `markstay_preserve.py` , the single source of the AI editing contract phrased as
  an agent instruction (mitigation #1). Prints the instruction to seed a system
  prompt / `AGENTS.md`, or `--wrap`s a document into a ready editing prompt.
- `install.sh` + `hooks/pre-commit` , the linter's regeneration diff wired into a
  git pre-commit hook (mitigation #2). `install.sh` vendors the linter into a target
  repo's `.markstay/`, generates the preservation instruction, and installs the hook
  so a commit that drops, duplicates, or relocates a stay is blocked.

```bash
cd adopt
python3 test_adopt.py                       # 31/31 (helper + temp-repo hook tests)
python3 markstay_preserve.py                # print the preservation instruction
./install.sh /path/to/your/repo             # vendor linter + install the hook
```

## License

Code under MIT; prose and result write-ups under CC BY 4.0, matching the site.
