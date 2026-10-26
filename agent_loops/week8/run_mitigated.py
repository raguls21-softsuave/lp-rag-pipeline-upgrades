"""
Week 8 Task Set F, requirement 4: exactly ONE mitigation for the top
failure mode found in the "before" run -- under_flagging (5/10 cases: the
agent stopped before calling flag_missing_clause for every playbook clause
type that's genuinely absent).

The mitigation is a completeness checklist appended to the system prompt
(reviewers/prompts.COMPLETENESS_CHECKLIST). Nothing else about the
agent, its tools, or its budget changes between before/after -- the only
difference between the two runs is prompt="baseline" vs "mitigated".

    python -m week8.run_mitigated
"""

from __future__ import annotations
import os
import sys

from week8.trajectory_eval import RESULTS_DIR, aggregate, print_summary, run_batch, save

_LOCK_PATH = RESULTS_DIR / ".after.lock"


def _acquire_lock() -> bool:
    """This Windows environment spawned a duplicate process per background
    command (confirmed via process listing), both racing the same daily
    Groq quota. An atomic O_CREAT|O_EXCL lock makes a duplicate exit
    immediately instead of silently doubling API usage."""
    RESULTS_DIR.mkdir(exist_ok=True)
    try:
        fd = os.open(_LOCK_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        return True
    except FileExistsError:
        return False


def main() -> int:
    if not _acquire_lock():
        print(f"Another run_mitigated process holds {_LOCK_PATH}; exiting. "
              f"Delete that file if the process is actually dead.", file=sys.stderr)
        return 1
    try:
        import composition
        rows = run_batch(lambda: composition.build_agent(prompt="mitigated"), "after")
        summary = aggregate(rows)
        print_summary("after", summary)
        print(f"\nSaved to {save('after', rows, summary)}")
        return 0
    finally:
        _LOCK_PATH.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
