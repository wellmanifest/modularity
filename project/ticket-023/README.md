# Ticket 023: Add read-only DockURI v1 catalog and live conformance tests for Modularity standard

- **ID**: ticket-023
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-29

## Goal and scope

Expose a closed, non-authoritative DockURI v1 read-only catalog at
`src/dockuri.json` for five existing pure/read Modularity helpers in
`src/modularity.py` and `src/modularity_io.py`, verified by a zero-skip stdlib
conformance suite at `tests/test_dockuri_manifest.py`.

Out of scope:
- Granting execution, review, merge, or approval authority.
- Modifying existing validation semantics or adding runtime dependencies.
- Modifying files managed by `wellmanifest/new-project`.

## Acceptance criteria

- [x] AC-01: `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` passes with all 5 DockURI operations live-invoked and 0 skipped tests.
- [x] AC-02: `./project/governance-check.sh` reports `GOV-PASS`.
- [x] AC-03: `wellman check --json` passes and native CoTutorial `fleet-check` produces a verified receipt.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
