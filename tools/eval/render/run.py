#!/usr/bin/env python3
"""markstay render/formatter survival matrix.

Does a markstay marker survive the Markdown toolchain an adopter actually pushes
their `.md` through? This harness runs a pinned, representative set of formatters,
renderers, and HTML sanitizers over a small fixture corpus and records a
parser-verified verdict per (tool, axis) cell.

Two axes, two oracles (see classify.py):

- SOURCE ROUND-TRIP (md -> md): the load-bearing axis. markstay's value is
  edit-survival, so the question that matters is "does my formatter preserve the
  marker, on the right block, when it reflows the doc?". Oracle = the reference
  linter's `lint_diff` (DROPPED / RELOCATED / DUPLICATED) plus a marker-cleanliness
  check; a §8 hash drift on reflow is expected and never fails a cell.
- RENDER-EMIT (md -> HTML): the visibility axis. The marker should be invisible in
  the render (the good default for an HTML comment) and must not leak as visible
  text. For rehype-stay's `id=` emit, the third column measures whether the anchor
  survives an HTML sanitizer.

Offline and deterministic: every tool runs locally over vendored fixtures, no
network. Run the classifier self-tests first (test_render.py) so the matrix is only
trusted once the oracle is proven on hand-labelled cases.

    ./.venv/bin/python run.py --pandoc-dir DIR    # write results.json + MATRIX.md + versions.json
    ./.venv/bin/python run.py --pandoc-dir DIR --print    # also print the matrix to stdout
    python3 run.py --pandoc-dir DIR --pandoc-only    # re-measure the pandoc rows alone
    python3 run.py --pandoc-dir DIR --check-pandoc 3.1.13 3.2    # print, write nothing

pandoc is measured at two releases, because its native `markdown` writer behaves
differently on either side of 3.2 (see PANDOC_PINS). DIR holds the release binaries,
one directory per version; README.md § Setup says how to fill it.

A full run needs mdformat + cmarkgfm + markdown (the eval venv); it re-execs into
./.venv if it was started with a bare python that cannot import them. The two
pandoc-only modes need only markdown-it-py, which the classifier imports.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]                       # umbrella root
VENV_PY = HERE / ".venv" / "bin" / "python"


def reexec_into_venv():
    """Restart under the eval venv, or return if there is none or we are in it.

    A venv's bin/python symlinks to the base interpreter, so comparing resolved
    executable paths is unreliable; an env sentinel both detects "already re-exec'd"
    and prevents an infinite loop when the venv itself lacks the modules.
    """
    if VENV_PY.exists() and not os.environ.get("MARKSTAY_RENDER_REEXEC"):
        os.environ["MARKSTAY_RENDER_REEXEC"] = "1"
        os.execv(str(VENV_PY), [str(VENV_PY), str(Path(__file__).resolve()), *sys.argv[1:]])


def load_python_renderers():
    """Import the in-process renderers a full run needs and a pandoc-only run does not."""
    global mdformat, cmarkgfm, markdown
    try:
        import mdformat
        import cmarkgfm
        import markdown
    except ModuleNotFoundError:
        reexec_into_venv()
        raise


try:
    import markdown_it  # noqa: F401  (classify needs it, in every mode)
except ModuleNotFoundError:
    reexec_into_venv()
    raise

sys.path.insert(0, str(ROOT / "linter"))     # reuse the reference linter (lint_diff)
import markstay_lint as L  # noqa: E402

import classify  # noqa: E402

JS = HERE / "js" / "render.mjs"
FIX = HERE / "fixtures"

# The pandoc releases measured, by role. Both stay pinned: 3.2 (2024-05-11) changed how
# the native `markdown` writer emits a raw HTML block, and releases from before the
# change are still what some distributions package. `pandoc` is the older behaviour,
# `pandoc-new` the newer.
PANDOC_PINS = {"pandoc": "3.1.3", "pandoc-new": "3.15"}
PANDOC_URL = ("https://github.com/jgm/pandoc/releases/download/%s/"
              "pandoc-%s-linux-amd64.tar.gz")
PANDOC_BIN = {}                              # version -> binary, filled by find_pandoc


# --- tool runners ----------------------------------------------------------

def _run(cmd, text):
    p = subprocess.run(cmd, input=text, capture_output=True, text=True, cwd=str(HERE))
    return {"out": p.stdout, "err": p.stderr.strip() or None, "rc": p.returncode}


def run_node(tool, text):
    return _run(["node", str(JS), tool], text)


def run_prettier(text):
    return _run(["prettier", "--parser", "markdown"], text)


def run_pandoc(version, fmt, text):
    return _run([PANDOC_BIN[version], "-f", fmt, "-t", fmt], text)


def find_pandoc(version, pandoc_dir):
    """Resolve the binary for exactly ``version``, or exit saying how to get it.

    A version that does not match is refused rather than measured, so a verdict
    cannot be recorded against a release that did not produce it.
    """
    candidates = ["pandoc"]
    if pandoc_dir:
        candidates.insert(0, str(Path(pandoc_dir).resolve() / version / "bin" / "pandoc"))
    for cmd in candidates:
        if _ver_cli([cmd, "--version"], "pandoc ") == version:
            PANDOC_BIN[version] = cmd
            return
    where = pandoc_dir or "DIR"
    raise SystemExit(
        "pandoc %s not found (looked at: %s). Nothing was written. To get it:\n"
        "  mkdir -p %s/%s\n"
        "  curl -fL %s | tar xz -C %s/%s --strip-components=1\n"
        "then pass --pandoc-dir %s. Other platforms: "
        "https://github.com/jgm/pandoc/releases/tag/%s"
        % (version, ", ".join(candidates), where, version,
           PANDOC_URL % (version, version), where, version, where, version))


def run_mdformat(text):
    return {"out": mdformat.text(text), "err": None, "rc": 0}


def run_cmarkgfm(text):
    # Default (safe) mode = GitHub's posture: raw HTML, including our comment, is
    # omitted from the render rather than passed through. This is exactly the §3.1
    # claim under test: invisible in the GitHub render.
    return {"out": cmarkgfm.github_flavored_markdown_to_html(text), "err": None, "rc": 0}


def run_pymarkdown(text):
    # python-markdown is MkDocs' engine (markstay's own site). tables + fenced_code
    # are the representative extensions every MkDocs theme enables.
    return {"out": markdown.markdown(text, extensions=["tables", "fenced_code"]),
            "err": None, "rc": 0}


# --- the pinned tool set ---------------------------------------------------
# axis: roundtrip | render | sanitize. `run` maps fixture markdown -> a result
# dict. `remediation` is the §13 answer printed for a non-green cell.

HTML_FIXTURES = ["blocks", "blocks_trailing", "hash", "rows"]

# The row carrier originally discharged §14's gate and is normative under §5.6, so
# it contributes to each tool's headline verdict as well as its detailed section.


def pandoc_tools(role, native_remediation):
    """The gfm and native-writer round-trips for one pinned pandoc release."""
    version = PANDOC_PINS[role]
    return [
        {"key": role + "-gfm", "label": "pandoc %s (gfm → gfm)" % version,
         "axis": "roundtrip", "run": lambda t: run_pandoc(version, "gfm", t),
         "fixtures": HTML_FIXTURES},
        {"key": role + "-markdown", "label": "pandoc %s (markdown → markdown)" % version,
         "axis": "roundtrip", "run": lambda t: run_pandoc(version, "markdown", t),
         "fixtures": HTML_FIXTURES, "remediation": native_remediation},
    ]


TOOLS = [
    # --- source round-trip (md -> md) -------------------------------------
    {"key": "prettier", "label": "prettier", "axis": "roundtrip",
     "run": run_prettier, "fixtures": HTML_FIXTURES},
    {"key": "mdformat", "label": "mdformat", "axis": "roundtrip",
     "run": run_mdformat, "fixtures": HTML_FIXTURES},
    {"key": "remark", "label": "remark + remark-stringify", "axis": "roundtrip",
     "run": lambda t: run_node("remark", t), "fixtures": HTML_FIXTURES},
    *pandoc_tools("pandoc", "use the `gfm` writer, which preserves both block and row "
                            "carriers"),
    *pandoc_tools("pandoc-new", "keep a block marker on its own line with a blank line "
                                "before it, or use the `gfm` writer; a row marker needs "
                                "the `gfm` writer"),
    {"key": "remark-mdx", "label": "remark-mdx (§3.2 round-trip)", "axis": "roundtrip",
     "run": lambda t: run_node("remark-mdx", t), "fixtures": ["mdx"]},

    # --- render-emit (md -> HTML) -----------------------------------------
    {"key": "github", "label": "GitHub (cmark-gfm)", "axis": "render",
     "run": run_cmarkgfm, "fixtures": HTML_FIXTURES},
    {"key": "markdown-it", "label": "markdown-it (html: true)", "axis": "render",
     "run": lambda t: run_node("markdown-it", t), "fixtures": HTML_FIXTURES},
    {"key": "markdown-it-default", "label": "markdown-it (default, html: false)", "axis": "render",
     "run": lambda t: run_node("markdown-it-default", t), "fixtures": HTML_FIXTURES,
     "remediation": "the default config HTML-escapes the comment to visible text; set "
                    "`html: true`, or rely on the consumer detecting a missing expected marker"},
    {"key": "marked", "label": "marked", "axis": "render",
     "run": lambda t: run_node("marked", t), "fixtures": HTML_FIXTURES},
    {"key": "python-markdown", "label": "python-markdown (MkDocs)", "axis": "render",
     "run": run_pymarkdown, "fixtures": HTML_FIXTURES},
    {"key": "mdx", "label": "MDX (@mdx-js/mdx)", "axis": "render", "classifier": "mdx",
     "run": lambda t: run_node("mdx", t), "fixtures": ["mdx", "blocks"], "primary": "mdx",
     "remediation": "the HTML-comment form is invalid MDX and is rejected at compile; "
                    "use the §3.2 `{/* stay:id */}` form (which compiles away invisibly)"},

    # --- sanitizers over rehype-stay's id= emit (gap 4) -------------------
    {"key": "rehype-sanitize", "label": "rehype-sanitize", "axis": "sanitize",
     "fixtures": ["blocks", "blocks_trailing"],
     "remediation": "GitHub's schema clobbers `id` to `user-content-<id>`, so the "
                    "anchor survives but the `doc.md#stay-id` deep link must target "
                    "the prefixed id (or the consumer re-derives it)"},
    {"key": "dompurify", "label": "DOMPurify", "axis": "sanitize",
     "fixtures": ["blocks", "blocks_trailing"]},
]

CLASSIFIERS = {
    "roundtrip": classify.roundtrip_verdict,
    "render": classify.render_verdict,
    "sanitize": classify.sanitizer_verdict,
    "mdx": classify.mdx_verdict,
}


def load_fixture(key):
    return (FIX / f"{key}.md").read_text()


def process_tool(tool):
    """Run one tool over its fixtures; return (cell, per_fixture_records)."""
    axis = tool["axis"]
    classifier = CLASSIFIERS[tool.get("classifier", axis)]
    records = []

    for fx in tool["fixtures"]:
        md = load_fixture(fx)
        if axis == "sanitize":
            # Sanitizers run over rehype-stay's emitted HTML, not the raw markdown.
            emit = run_node("rehype-stay", md)
            if emit["rc"] != 0:
                records.append({"fixture": fx, "verdict": "ERROR",
                                "note": "rehype-stay emit failed: %s" % classify._first_line(emit["err"])})
                continue
            res = run_node(tool["key"], emit["out"])
            v = classifier(emit["out"], res)
        else:
            res = tool["run"](md)
            v = classifier(md, res)
        records.append({"fixture": fx, **v})
    return make_cell(tool, records), records


def make_cell(tool, records):
    """The tool's matrix cell, derived from its per-fixture records alone."""
    axis = tool["axis"]
    # Cell verdict = worst across fixtures, except MDX whose headline is its §3.2
    # (primary) fixture; the HTML-comment ERROR is the documented limitation, noted
    # but not the headline.
    sev_axis = "render" if axis == "render" else axis
    headline = records
    if tool.get("primary"):
        primary = next(r for r in records if r["fixture"] == tool["primary"])
        cell_verdict = primary["verdict"]
    else:
        cell_verdict = classify.worst(sev_axis, [r["verdict"] for r in headline])

    # Cell note: the note from the fixture that produced the headline verdict, plus a
    # short tail when a non-primary fixture diverges (e.g. trailing vs marker-only).
    lead = next(r for r in headline if r["verdict"] == cell_verdict)
    note = lead["note"]
    divergent = sorted({r["fixture"] for r in headline if r["verdict"] != cell_verdict})
    if tool.get("primary"):
        others = [r for r in headline if r["fixture"] != tool["primary"]]
        if others:
            note += "; %s fixture: %s" % (others[0]["fixture"], others[0]["verdict"])
    elif divergent:
        note += " (differs on: %s)" % ", ".join(divergent)

    return {
        "key": tool["key"], "label": tool["label"], "axis": axis,
        "verdict": cell_verdict, "note": note,
        "remediation": tool.get("remediation"),
        "fixtures": {r["fixture"]: {"verdict": r["verdict"], "note": r["note"]} for r in records},
    }


# --- version pinning -------------------------------------------------------

PYTHON_PACKAGES = ("mdformat", "cmarkgfm", "markdown", "markdown-it-py")
NPM_PACKAGES = ("markdown-it", "marked", "remark-parse", "remark-stringify",
                "remark-mdx", "@mdx-js/mdx", "rehype-sanitize", "dompurify",
                "remark-rehype", "rehype-stringify")
VERSION_KEYS = (*PANDOC_PINS, "prettier", "node", "python", *PYTHON_PACKAGES,
                *("npm:" + name for name in NPM_PACKAGES))


def _ver_cli(cmd, prefix=""):
    try:
        out = subprocess.run(cmd, capture_output=True, text=True).stdout.strip()
        return out.splitlines()[0].replace(prefix, "").strip() if out else "?"
    except Exception as e:  # noqa: BLE001
        return "unavailable: %s" % e


def capture_versions():
    import importlib.metadata as md
    versions = {
        **PANDOC_PINS,                       # find_pandoc has matched each binary
        "prettier": _ver_cli(["prettier", "--version"]),
        "node": _ver_cli(["node", "--version"]),
        "python": sys.version.split()[0],
    }
    for pkg in PYTHON_PACKAGES:
        try:
            versions[pkg] = md.version(pkg)
        except Exception:  # noqa: BLE001
            versions[pkg] = "unavailable"
    # JS renderers from the pinned lockfile.
    lock = HERE / "js" / "package-lock.json"
    if lock.exists():
        data = json.loads(lock.read_text())
        for name in NPM_PACKAGES:
            p = data.get("packages", {}).get("node_modules/" + name)
            if p:
                versions["npm:" + name] = p["version"]
    return versions


# --- matrix rendering ------------------------------------------------------

VERDICT_MARK = {
    "SURVIVES": "✅ SURVIVES", "INVISIBLE": "✅ INVISIBLE", "ID_SURVIVES": "✅ ID kept",
    "MANGLED": "⚠️ MANGLED", "ID_PREFIXED": "⚠️ ID renamed",
    "ROW_ESCAPED": "❌ LEFT ITS ROW",
    "LEAKED_VISIBLE": "❌ LEAKED", "DROPPED": "❌ DROPPED", "RELOCATED": "❌ RELOCATED",
    "DUPLICATED": "❌ DUPLICATED", "ID_STRIPPED": "❌ ID stripped",
    "ERROR": "❌ ERROR",
}


def render_matrix_md(cells, versions):
    by_axis = {"roundtrip": [], "render": [], "sanitize": []}
    for c in cells:
        by_axis[c["axis"]].append(c)

    out = []
    out.append("# markstay render-survival matrix\n")
    out.append("Does a `stay:` marker survive the Markdown toolchain people push `.md` "
               "through? Each verdict is parser-verified by the reference linter "
               "(round-trip) or by HTML inspection (render/sanitize), not grepped. "
               "Generated by `run.py`; the classifier is proven on hand-labelled cases "
               "in `test_render.py`. Parser mode pinned: `%s`.\n" % classify.PARSE_MODE)
    out.append("Legend: ✅ survives · ⚠️ survives but degraded "
               "(named below) · ❌ lost.\n")

    out.append("## Source round-trip (md → md): the load-bearing axis\n")
    out.append("Does the formatter preserve the marker, on the right block, when it "
               "reflows the doc? A §8 hash drift on reflow is expected and is **not** a "
               "failure.\n")
    out.append("| Tool | Verdict | Notes |")
    out.append("|------|---------|-------|")
    for c in by_axis["roundtrip"]:
        out.append("| `%s` | %s | %s |" % (c["label"], VERDICT_MARK[c["verdict"]], _cellnote(c)))
    out.append("")
    out.append("**pandoc's native `markdown` writer changed at 3.2 (2024-05-11).** "
               "Before 3.2, a marker with a blank line before it, or directly under a "
               "heading, fence or table, comes out inside a fenced `{=html}` block and "
               "is lost. From 3.2 it comes out as the same plain comment. On both sides, a marker with no blank line between it and the "
               "paragraph, list or quote above it becomes a "
               "`` `<!-- ... -->`{=html} `` code span, and a row marker leaves its row. "
               "The `gfm` writer is clean on both sides. Measured at every release from "
               "3.0 to 3.15 and at 2.9.2.1, 2.17.1.1 and 2.19.2; `FINDINGS.md` has the "
               "boundary measurement.\n")
    out.append("Per fixture, for the native writer:\n")
    native = [c for c in by_axis["roundtrip"] if c["key"] in
              [role + "-markdown" for role in PANDOC_PINS]]
    out.append("| Fixture | %s |" % " | ".join("`%s`" % c["label"] for c in native))
    out.append("|---------|%s" % ("---------|" * len(native)))
    for fx in HTML_FIXTURES:
        out.append("| `%s` | %s |" % (fx, " | ".join(
            VERDICT_MARK[c["fixtures"][fx]["verdict"]] for c in native)))
    out.append("")

    out.append("## Render-emit (md → HTML): the visibility axis\n")
    out.append("The marker should be invisible in the render (the good default for a "
               "comment) and must not leak as visible text.\n")
    out.append("| Tool | Verdict | Notes |")
    out.append("|------|---------|-------|")
    for c in by_axis["render"]:
        out.append("| `%s` | %s | %s |" % (c["label"], VERDICT_MARK[c["verdict"]], _cellnote(c)))
    out.append("")

    out.append("## Table-row carrier (in-cell marker), the historical §14 gate "
               "now settled by §5.6\n")
    out.append("A GFM row is one line. A §5.6 writer has one canonical carrier "
               "position, inside the **last cell** before the closing pipe; a reader "
               "accepts a `subhash` marker anywhere on an accepted body-row source "
               "line. This measurement discharged the gate that §14 originally placed "
               "on table-row identity. In this blank-surrounded standalone "
               "fixture both built-in profiles select the same containing block, so "
               "the round-trip oracle adds a row-level test: the marker must come out "
               "as a `subhash` stay on an accepted §5.6 body row with the same exact "
               "cell signature and selected container (❌ LEFT ITS ROW when it does "
               "not).\n")
    out.append("| Tool | Axis | Verdict | Notes |")
    out.append("|------|------|---------|-------|")
    for c in cells:
        fx = c["fixtures"].get("rows")
        if not fx:
            continue
        out.append("| `%s` | %s | %s | %s |"
                   % (c["label"], c["axis"], VERDICT_MARK[fx["verdict"]], fx["note"]))
    out.append("")

    out.append("## Anchor after sanitizer (rehype-stay `id=` emit): gap 4\n")
    out.append("Does the HTML `id=` that makes `doc.md#stay-id` resolve survive an HTML "
               "sanitizer?\n")
    out.append("| Sanitizer | Verdict | Notes |")
    out.append("|-----------|---------|-------|")
    for c in by_axis["sanitize"]:
        out.append("| `%s` | %s | %s |" % (c["label"], VERDICT_MARK[c["verdict"]], _cellnote(c)))
    out.append("")

    out.append("## Pinned versions\n")
    out.append("A re-run on a version bump re-measures rather than trusting these "
               "verdicts (see `versions.json`).\n")
    out.append("| Tool | Version |")
    out.append("|------|---------|")
    for k, v in versions.items():
        out.append("| `%s` | %s |" % (k, v))
    out.append("")
    return "\n".join(out)


_GREEN = ("SURVIVES", "INVISIBLE", "ID_SURVIVES")


def _cellnote(c):
    note = c["note"]
    # Show the §13 remediation when the headline verdict is non-green, OR when a
    # green headline still hides a per-fixture failure (MDX: §3.2 renders fine, but
    # the HTML-comment form is rejected, so the adopter needs that caveat).
    fixture_failed = any(v["verdict"] not in _GREEN
                         for v in c["fixtures"].values())
    if c["remediation"] and (c["verdict"] not in _GREEN or fixture_failed):
        note += "; **→** %s" % c["remediation"]
    return note


# --- main ------------------------------------------------------------------

def check_pandoc(wanted, pandoc_dir):
    """Print the pandoc verdicts at any releases, for locating a behaviour change."""
    for version in wanted:
        find_pandoc(version, pandoc_dir)
    for version in wanted:
        for fmt in ("gfm", "markdown"):
            for fx in HTML_FIXTURES:
                md = load_fixture(fx)
                v = classify.roundtrip_verdict(md, run_pandoc(version, fmt, md))
                print("%-8s %-9s %-16s %-12s %s"
                      % (version, fmt, fx, v["verdict"], v["note"]))


PANDOC_KEYS = {role + suffix for role in PANDOC_PINS for suffix in ("-gfm", "-markdown")}


def carried_over(results):
    """What a --pandoc-only run keeps: (cells, records by tool, versions).

    Raises unless ``results`` is a complete measurement by this harness. Every
    non-pandoc tool needs one record per fixture, in order, and the cell those records
    produce, so an added, removed or relabelled tool or fixture is a mismatch and not a
    merge. It cannot see an edited fixture file, an upgraded tool, or an edited
    classifier or linter: each of those needs a full run.
    """
    import importlib.metadata

    def need(ok):
        if not ok:
            raise ValueError("results.json does not match this harness")

    need(set(results) == {"parse_mode", "versions", "cells", "records"})
    need(results["parse_mode"] == classify.PARSE_MODE)
    versions = results["versions"]
    need(set(versions) == set(VERSION_KEYS))
    need(all(isinstance(v, str) and v for v in versions.values()))
    # The classifier parses with it, so both halves of the matrix need the same one.
    need(versions["markdown-it-py"] == importlib.metadata.version("markdown-it-py"))

    kept = [t for t in TOOLS if t["key"] not in PANDOC_KEYS]
    cells = [c for c in results["cells"] if c["key"] not in PANDOC_KEYS]
    records = [r for r in results["records"] if r["tool"] not in PANDOC_KEYS]
    need([(r["tool"], r["fixture"]) for r in records]
         == [(t["key"], fx) for t in kept for fx in t["fixtures"]])
    need(all(set(r) == {"tool", "axis", "fixture", "verdict", "note"}
             and r["verdict"] in VERDICT_MARK and isinstance(r["note"], str)
             for r in records))
    by_tool = {t["key"]: [r for r in records if r["tool"] == t["key"]] for t in kept}
    need(all(r["axis"] == t["axis"] for t in kept for r in by_tool[t["key"]]))
    need(cells == [make_cell(t, by_tool[t["key"]]) for t in kept])
    return ({c["key"]: c for c in cells}, by_tool, {**versions, **PANDOC_PINS})


def load_carried_over():
    """`carried_over` on the results file, or the one refusal for anything amiss."""
    try:
        return carried_over(json.loads((HERE / "results.json").read_text()))
    except (OSError, ValueError, LookupError, TypeError, AttributeError, ImportError):
        raise SystemExit(
            "--pandoc-only needs a results.json that this harness wrote in full, with the "
            "same tools, fixtures, parser mode and markdown-it-py. This one does not "
            "match; run without --pandoc-only. Nothing was written.") from None


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--print", action="store_true", help="print the matrix to stdout")
    ap.add_argument("--no-self-test", action="store_true",
                    help="skip the classifier self-tests (not recommended)")
    ap.add_argument("--pandoc-dir", metavar="DIR",
                    help="directory holding <version>/bin/pandoc for each pinned release; "
                         "a `pandoc` on PATH is used for the version it reports")
    ap.add_argument("--pandoc-only", action="store_true",
                    help="re-measure the pandoc rows and carry every other record and "
                         "version over from results.json unchanged")
    ap.add_argument("--check-pandoc", nargs="+", metavar="VERSION",
                    help="print the pandoc verdicts at these releases and write nothing")
    args = ap.parse_args()

    if not (args.pandoc_only or args.check_pandoc):
        load_python_renderers()

    if not args.no_self_test:
        import test_render
        test_render.run_self_tests()  # raises on failure: the matrix is untrusted otherwise

    if args.check_pandoc:
        check_pandoc(args.check_pandoc, args.pandoc_dir)
        return

    kept = load_carried_over() if args.pandoc_only else None
    for version in PANDOC_PINS.values():
        find_pandoc(version, args.pandoc_dir)

    versions = kept[2] if kept else capture_versions()

    cells = []
    all_records = []
    for tool in TOOLS:
        if kept and tool["key"] not in PANDOC_KEYS:
            cells.append(kept[0][tool["key"]])
            all_records.extend(kept[1][tool["key"]])
            print("  %-34s %s (carried over)" % (tool["label"], cells[-1]["verdict"]),
                  file=sys.stderr)
            continue
        cell, records = process_tool(tool)
        cells.append(cell)
        for r in records:
            all_records.append({"tool": tool["key"], "axis": tool["axis"], **r})
        print("  %-34s %s" % (cell["label"], cell["verdict"]), file=sys.stderr)

    results = {"parse_mode": classify.PARSE_MODE, "versions": versions,
               "cells": cells, "records": all_records}
    (HERE / "versions.json").write_text(json.dumps(versions, indent=2) + "\n")
    (HERE / "results.json").write_text(json.dumps(results, indent=2) + "\n")

    matrix = render_matrix_md(cells, versions)
    (HERE / "MATRIX.md").write_text(matrix)
    print("wrote results.json, MATRIX.md, versions.json", file=sys.stderr)
    if args.print:
        print(matrix)


if __name__ == "__main__":
    main()
