# SPDX-License-Identifier: AGPL-3.0-or-later
"""The admin Profiles & Repositories page offers no GC option (G4, ADR-0056).

``--gc`` is a deprecated no-op: module retirement and the orphan sweep run on
every index run. A checkbox that does nothing invites operators to believe
cleanup needs it (and to leave it unticked, believing nothing is cleaned).
Vitest covers ``src/lib`` only, so this reads the sources the page renders,
like tests/test_site_ssr_fetch_routes_exist.py: no input bound to GC is
rendered and no index request carries a ``gc`` field.
"""
from __future__ import annotations

import re
from pathlib import Path

SITE_SRC = Path(__file__).resolve().parents[1] / "site" / "src"


def _page_sources() -> str:
    files = [
        SITE_SRC / "pages" / "admin" / "repos.astro",
        SITE_SRC / "pages" / "admin" / "_repos-island.tsx",
        *sorted((SITE_SRC / "components" / "repos").glob("*.ts*")),
    ]
    return "\n".join(f.read_text(encoding="utf-8") for f in files)


def test_the_repositories_page_renders_no_gc_control_and_sends_no_gc_field():
    source = _page_sources()
    assert "/index-all" in source and "max_workers" in source, (
        "precondition: the sources that send the index requests are read")
    assert "full-checkbox" in source, "precondition: the index options are read"

    # An identifier, test id or label made of the word gc in any spelling
    # (gc, GC, body.gc, index-all-gc-checkbox, noGc).
    found = re.findall(r"[^\n]*(?:(?<![A-Za-z])[Gg][Cc](?![a-z])|[a-z]Gc(?![a-z]))[^\n]*", source)
    assert found == [], f"the page mentions a GC option: {found}"
