"""Command-line interface.

    bds run [--root DIR] [--no-fail]     run the pipeline; exit 2 if a quality gate fails
    bds validate                          check configuration and source files only
    bds profile FILE                      profile any CSV/Excel file
    bds onboard FILE --name N [--crop C] [--ai]   draft a data contract for a new source
    bds review export | apply FILE        steward review loop
    bds docs                              regenerate the data catalogue from config
    bds generate                          (re)create the synthetic demo data
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import pandas as pd

EXIT_OK, EXIT_ERROR, EXIT_GATE_FAILED = 0, 1, 2


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO,
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s", datefmt="%H:%M:%S")


def cmd_run(a) -> int:
    from bds.pipeline import run
    r = run(root=a.root)
    s = r["summary"]
    print(f"\nRun {s['run_id']}  |  {s['silver_observations']:,} observations from {s['sources_loaded']} sources")
    print(f"usable {s['usable_pct']}%  |  quarantined {s['quarantined']}  |  review items {s['review_items']}"
          f"  |  low-precision trials {s['low_precision_trials']}")
    for g in s["gates"]:
        print(f"  gate {g['gate']:<22} {g['value']!s:>8} {g['threshold']:<8} {'PASS' if g['passed'] else 'FAIL'}")
    print(f"Dashboard: {r['settings'].output_dir / 'data_quality_dashboard.html'}")
    if not s["gates_passed"] and not a.no_fail:
        print("Quality gate FAILED - outputs written for diagnosis, but do not publish.", file=sys.stderr)
        return EXIT_GATE_FAILED
    return EXIT_OK


def cmd_validate(a) -> int:
    from bds.config import load_settings
    from bds.ingest import load_bronze
    from bds.standardize import MasterData
    st = load_settings(a.root)
    md = MasterData.load(st.master_dir)
    problems = []
    for c in st.sources:
        traits = list(c.long.get("traits", {}).values()) if c.layout == "long" else [t.trait_id for t in
                                                                                     c.traits.values()]
        problems += [f"{c.source_system}: trait '{t}' not in ontology" for t in traits if t not in md.traits.index]
    ing = load_bronze(st)
    problems += [f"{e['source_system']}: {e['error']}" for e in ing.schema_errors]
    print(f"{len(st.sources)} source contracts, {len(st.rules)} rules, {len(md.traits)} traits, "
          f"config fingerprint {st.fingerprint()}")
    for m in ing.manifest:
        print(f"  {m['source_system']:<14} {m['status']:<9} rows={m.get('rows', '-'):<6} {m['file']}")
    for p in problems:
        print(f"  PROBLEM {p}")
    return EXIT_ERROR if problems else EXIT_OK


def cmd_profile(a) -> int:
    from bds.config import load_settings
    from bds.onboard import profile, read_any
    st = load_settings(a.root)
    df, fmt = read_any(Path(a.file))
    print(f"{a.file}: {len(df)} rows x {df.shape[1]} columns ({fmt})")
    with pd.option_context("display.max_colwidth", 50, "display.width", 200):
        print(profile(df, st.missing_tokens).to_string(index=False))
    return EXIT_OK


def cmd_onboard(a) -> int:
    from bds.config import load_settings
    from bds.onboard import draft_contract, write_draft
    st = load_settings(a.root)
    contract, prof, notes = draft_contract(Path(a.file).resolve(), a.name, st, crop=a.crop, use_ai=a.ai)
    y, m = write_draft(contract, notes, prof, st)
    print(f"Draft contract: {y}\nProfile:        {m}")
    print(f"Mapped {len(contract['fields'])} fields and {len(contract['traits'])} traits. Open points:")
    for n in notes:
        print(f"  - {n}")
    return EXIT_OK


def cmd_review(a) -> int:
    from bds.config import load_settings
    from bds.review import DecisionError, apply_decisions
    st = load_settings(a.root)
    if a.action == "export":
        from bds.pipeline import run
        r = run(root=a.root, deliverables=False)
        path = st.output_dir / "steward_review_queue.csv"
        st.output_dir.mkdir(parents=True, exist_ok=True)
        r["review_queue"].to_csv(path, index=False)
        print(f"{len(r['review_queue'])} items -> {path}\nFill 'decision' (accept/map/register/reject/alias) "
              f"and 'target', then: bds review apply {path}")
        return EXIT_OK
    if not a.file:
        print("bds review apply needs a decisions file", file=sys.stderr)
        return EXIT_ERROR
    try:
        log = apply_decisions(pd.read_csv(a.file, dtype=str), st.master_dir, user=a.user)
    except DecisionError as exc:
        print(exc, file=sys.stderr)
        return EXIT_ERROR
    print(f"Applied {len(log)} decisions; audit trail in {st.master_dir / 'changelog.csv'}")
    return EXIT_OK


def cmd_docs(a) -> int:
    from bds.config import load_settings
    from bds.docs_gen import write_catalog
    print(f"Wrote {write_catalog(load_settings(a.root))}")
    return EXIT_OK


def cmd_generate(a) -> int:
    from bds import generate
    generate.main()
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="bds", description="Breeding data stewardship pipeline")
    p.add_argument("--root", default=None, help="project root (default: this repository)")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run the full pipeline")
    r.add_argument("--no-fail", action="store_true", help="exit 0 even if a quality gate fails")
    sub.add_parser("validate", help="check config and source files without running")
    pr = sub.add_parser("profile", help="profile a CSV or Excel file")
    pr.add_argument("file")
    ob = sub.add_parser("onboard", help="draft a data contract for a new source file")
    ob.add_argument("file")
    ob.add_argument("--name", required=True, help="source_system name, e.g. partner_x")
    ob.add_argument("--crop", default=None)
    ob.add_argument("--ai", action="store_true", help="ask Claude to suggest mappings for unmatched columns")
    rv = sub.add_parser("review", help="steward review loop")
    rv.add_argument("action", choices=["export", "apply"])
    rv.add_argument("file", nargs="?")
    rv.add_argument("--user", default=None, help="name recorded in the changelog")
    sub.add_parser("docs", help="regenerate docs/generated/data_catalog.md")
    sub.add_parser("generate", help="create the synthetic demo dataset")
    a = p.parse_args(argv)
    _setup_logging(a.verbose)
    handlers = {"run": cmd_run, "validate": cmd_validate, "profile": cmd_profile, "onboard": cmd_onboard,
                "review": cmd_review, "docs": cmd_docs, "generate": cmd_generate}
    try:
        return handlers[a.cmd](a)
    except Exception as exc:  # last-resort: readable message, non-zero exit, full trace with -v
        logging.getLogger("bds").error("%s: %s", type(exc).__name__, exc, exc_info=a.verbose)
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
