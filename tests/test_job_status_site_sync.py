# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every status an indexer job can have is one the site knows how to show.

``site/src/lib/jobs.ts`` holds the one table the pages render from; its vitest
suites check that each entry has a rendering of its own.
"""
import re
from pathlib import Path

from src.db.job_registry import _VALID_STATUSES

JOBS_TS = Path(__file__).resolve().parents[1] / "site" / "src" / "lib" / "jobs.ts"


def test_the_site_shows_exactly_the_statuses_a_job_can_have():
    table = re.search(r"^const JOB_STATUS = \{\n(.*?)^\} as const;", JOBS_TS.read_text(),
                      re.M | re.S)
    assert table, "the job status table of jobs.ts was not found"
    assert set(re.findall(r"^  (\w+): \{", table.group(1), re.M)) == _VALID_STATUSES
