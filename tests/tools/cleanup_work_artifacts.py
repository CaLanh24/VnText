# -*- coding: utf-8 -*-

"""Safe cleanup for the reproducible test workspace.

Only registered or explicitly audited disposable paths may be removed.  The
tool never deletes source trees, external fixtures, user data, or an
unclassified artifact.  New test output must use ``work_paths`` registration
instead of adding a name-based exception here.
"""

from __future__ import annotations

import sys
from pathlib import Path

def _tests_lib_on_path() -> None:
    cur = Path(__file__).resolve().parent
    while cur.name != "tests" and cur.parent != cur:
        cur = cur.parent
    lib = cur / "lib"
    p = str(lib)
    if p not in sys.path:
        sys.path.insert(0, p)

_tests_lib_on_path()
from bootstrap import bootstrap
TESTS, ROOT, LIB = bootstrap(__file__)

import argparse
from dataclasses import dataclass, field
import hashlib
import json
import math
import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from registry_storage import snapshot_bytes, snapshot_json, verify_cold, cold_records
from work_paths import (  # noqa: E402
    E2E_GAME_COPY,
    MANIFEST_PATH,
    WORK_ROOT,
    cleanup_target,
    dir_size_bytes,
    ensure_work_root,
    assert_artifact_under_work,
    ambient_scope,
    is_protected_path,
    kill_processes_using,
    make_deletion_provenance,
    path_under_work,
    processes_using,
    register_artifact,
    set_artifact_status,
    new_scope_id,
    RUN_OUTCOMES,
    ACTIVE_LIFECYCLE_STATES,
    LIFECYCLE_STATES,
)

EVIDENCE = WORK_ROOT / "evidence"
CLEANUP_MANIFEST = WORK_ROOT / "cleanup_manifest.json"
SIZE_REPORT = WORK_ROOT / "size_report_before_cleanup.json"
REPORT_INLINE_RECORD_LIMIT = 100
BUDGET_POLICY = json.loads((ROOT / "release/budget_policy.json").read_text(encoding="utf8"))
PROJECT_SIZE_LIMIT_BYTES = BUDGET_POLICY["default_project_bytes"]
# Owner call_4a1f654ae2e3411daf215456e67807d7 (2026-11-03) "Cho phép thử 7B có giới hạn": shared .dev-env cap 6 -> 11 GiB for ONE bounded local test of the official
# Hy-MT2-7B Q4_K_M GGUF (one model copy, no duplicate).  It does not widen the non-exempt checkout or any release budget.
PROJECT_EXEMPT_SIZE_LIMIT_BYTES = BUDGET_POLICY["shared_environment_bytes"]
RELEASE_TASK_BUDGET_ID = "release-0.1.5"
RELEASE_TASK_BUDGET_LIMIT_BYTES = 3 * 1024 ** 3
RELEASE_TASK_BUDGET_APPROVAL = (
    "Owner 2026-10-14 confirmed the new clean-source 0.1.5 epoch and a temporary "
    "3 GiB total non-exempt checkout cap for candidate/test 0.1.5 only; .dev-env "
    "remains capped at 3 GiB; preflight every phase and stop before exceeding the "
    "cap; terminal task cleanup must return non-exempt files to at most 1 GiB; "
    "do not delete old payloads or user data."
)
RELEASE_TASK_016_BUDGET_ID = "release-0.1.6"
RELEASE_TASK_016_BUDGET_APPROVAL = (
    "Owner 2026-10-18 explicitly approved 3 GiB temporary non-exempt artifacts "
    "for release-0.1.6 only; terminal cleanup returns to at most 1 GiB; "
    "shared .dev-env remains capped separately at 5 GiB."
)

RELEASE_TASK_017_BUDGET_ID = "release-0.1.7"
RELEASE_TASK_017_BUDGET_APPROVAL = (
    "Owner 2026-10-19 explicitly approved 3 GiB temporary non-exempt artifacts "
    "for release-0.1.7 only; terminal cleanup returns to at most 1 GiB; "
    "shared .dev-env remains capped separately at 5 GiB."
)

RELEASE_TASK_018_BUDGET_ID = "release-0.1.8"
RELEASE_TASK_018_BUDGET_APPROVAL = (
    "Owner 2026-10-19 explicitly approved 3 GiB temporary non-exempt artifacts "
    "for release-0.1.8 only; terminal cleanup returns to at most 1 GiB; "
    "shared .dev-env remains capped separately at 5 GiB."
)

RELEASE_TASK_019_BUDGET_ID = "release-0.1.9"
RELEASE_TASK_019_BUDGET_APPROVAL = (
    "Owner 2026-10-21 explicitly approved 3 GiB temporary non-exempt artifacts "
    "for release-0.1.9 only; terminal cleanup returns to at most 1 GiB; "
    "shared .dev-env remains capped separately at 6 GiB."
)
RELEASE_TASK_010_BUDGET_ID = "release-0.1.10"
RELEASE_TASK_010_BUDGET_APPROVAL = (
    "Owner 2026-10-23 replied 'Cho phép 3 GiB cho release 0.1.10' for the exact "
    "registered RELEASE_RUN/candidate-0.1.10 candidate/test scope; terminal cleanup "
    "returns to at most 1 GiB; shared .dev-env remains capped at 6 GiB; preserve "
    "history and user data; this approval is separate from release-0.1.9."
)
RELEASE_TASK_011_BUDGET_ID = "release-0.1.11"
RELEASE_TASK_011_BUDGET_APPROVAL = (
    "Owner 2026-10-24 replied 'Cho phép 3 GiB cho release 0.1.11' for the exact "
    "registered RELEASE_RUN/candidate-0.1.11 candidate/test scope; terminal cleanup "
    "returns to at most 1 GiB; shared .dev-env remains capped at 6 GiB; preserve "
    "history and user data; this approval is separate from all prior release budgets."
)
RELEASE_TASK_012_BUDGET_ID = "release-0.1.12"
RELEASE_TASK_012_BUDGET_APPROVAL = (
    "Owner 2026-10-25 authorized completion and publication of release-0.1.12; "
    "the standing 2026-10-24 measured release-allocation authorization admits "
    "an initial 3 GiB non-exempt ceiling for the exact registered candidate-0.1.12; "
    "terminal cleanup returns to at most 1 GiB, shared .dev-env stays at most 6 GiB; "
    "preserve all history, cache and user data."
)
RELEASE_TASK_013_BUDGET_ID = "release-0.1.13"
RELEASE_TASK_013_INITIAL_BUDGET_APPROVAL = (
    "Owner 2026-10-25 authorized completion and publication of release-0.1.13; "
    "the standing measured release-allocation rule admits a temporary 3 GiB "
    "non-exempt ceiling for the exact registered candidate-0.1.13; any higher "
    "cap must be limited to the measured requirement and recorded before use; "
    "terminal cleanup returns to at most 1 GiB, shared .dev-env stays at most "
    "6 GiB; preserve all history, cache and user data."
)
RELEASE_TASK_013_INITIAL_BUDGET_LIMIT_BYTES = 3 * 1024 ** 3
RELEASE_TASK_013_PREVIOUS_BUDGET_LIMIT_BYTES = 7 * 1024 ** 3
RELEASE_TASK_013_PREVIOUS_BUDGET_APPROVAL = (
    "Owner 2026-10-25 authorized completion and publication of release-0.1.13, and the "
    "2026-10-26 Owner instruction asks for Setup plus every supported direct updater route "
    "(0.1.8-0.1.12 and generic 0.1.7). Under the standing 2026-10-24 measured release-allocation "
    "authorization, the coordinator records a temporary 7 GiB non-exempt ceiling for the exact "
    "registered candidate-0.1.13 after the whole checkout measured 4.74 GiB with five reconstructed "
    "and verified public baseline trees (2580 MiB) and the stale candidate still present; the "
    "initial 3 GiB ceiling was insufficient and the projected build/package peak is about 6.6 GiB. "
    "Terminal cleanup returns to at most 1 GiB, shared .dev-env stays at most 6 GiB, and all "
    "history, cache and user data are preserved."
)
RELEASE_TASK_013_BUDGET_LIMIT_BYTES = 8704 * 1024 ** 2  # 8.5 GiB
RELEASE_TASK_013_BUDGET_APPROVAL = (
    "Owner 2026-10-25 authorized completion and publication of release-0.1.13, and the "
    "2026-10-26 Owner instruction asks for Setup plus every supported direct updater route "
    "(0.1.8-0.1.12 and generic 0.1.7). Under the standing 2026-10-24 measured release-allocation "
    "authorization, the coordinator records a temporary 8.5 GiB non-exempt ceiling for the exact "
    "registered candidate-0.1.13 after the whole checkout measured 6.91 GiB of the previous 7 GiB "
    "ceiling (five verified baseline trees, retained candidate and Setup evidence) and the final "
    "candidate build/package peak needs about 1.35 GiB more. Terminal cleanup returns to at most "
    "1 GiB, shared .dev-env stays at most 6 GiB, and all history, cache and user data are preserved."
)

RELEASE_TASK_014_BUDGET_ID = "release-0.1.14"
RELEASE_TASK_014_PREVIOUS_BUDGET_LIMIT_BYTES = 7 * 1024 ** 3
RELEASE_TASK_014_PREVIOUS_BUDGET_APPROVAL = (
    "Owner 2026-10-28 authorized diagnosis, the fixes and the release of 0.1.14 ('Xem báo cáo này xem đúng k, nếu đúng thì sửa cho bản update 0.1.14, "
    "sửa xong release'). Under the standing 2026-10-24 measured release-allocation authorization, the coordinator records a temporary 7 GiB "
    "non-exempt ceiling for the exact registered candidate-0.1.14 after the checkout measured 5.15 GiB (five verified public baseline trees kept "
    "for the supported direct updater routes) and the candidate build/package peak needs about 1.3 GiB more. Terminal cleanup returns to at most "
    "1 GiB, shared .dev-env stays at most 6 GiB, and all history, cache and user data are preserved. No epoch rebaseline authority of an earlier "
    "release is inherited."
)
RELEASE_TASK_014_BUDGET_LIMIT_BYTES = 8 * 1024 ** 3
RELEASE_TASK_014_BUDGET_APPROVAL = (
    "Owner 2026-10-28 authorized diagnosis, the fixes and the release of 0.1.14 ('Xem báo cáo này xem đúng k, nếu đúng thì sửa cho bản update 0.1.14, "
    "sửa xong release'). Under the standing 2026-10-24 measured release-allocation authorization, the coordinator records a temporary 8 GiB "
    "non-exempt ceiling for the exact registered candidate-0.1.14 after the checkout measured 5.41 GiB (the verified public baseline trees kept "
    "for the supported direct updater routes), the new 0.1.13 baseline tree needs about 0.46 GiB and the candidate build/package peak about "
    "1.2 GiB more; the 7 GiB first estimate left no margin for the measured need. Terminal cleanup returns to at most "
    "1 GiB, shared .dev-env stays at most 6 GiB, and all history, cache and user data are preserved. No epoch rebaseline authority of an earlier "
    "release is inherited."
)

RELEASE_TASK_015_BUDGET_ID = "release-0.1.15"
# Release 0.1.16 (NOT 0.1.6: RELEASE_TASK_016_BUDGET_ID below is the historical 0.1.6 task).
RELEASE_TASK_0116_BUDGET_ID = "release-0.1.16"
RELEASE_TASK_0117_BUDGET_ID = "release-0.1.17"
# Release 0.1.18 (the next patch after public 0.1.17; NOT 0.1.8: RELEASE_TASK_018_BUDGET_ID is the historical 0.1.8 task).
RELEASE_TASK_0118_BUDGET_ID = "release-0.1.18"
RELEASE_TASK_0118_PREVIOUS_BUDGET_LIMIT_BYTES = BUDGET_POLICY["release_0_1_18_initial_bytes"]     # 3 GiB initial ceiling (epochs 029/030 carry it)
RELEASE_TASK_0118_BUDGET_LIMIT_BYTES = BUDGET_POLICY["release_0_1_18_measured_bytes"]            # 4.5 GiB measured ceiling (current)
RELEASE_TASK_0118_PREVIOUS_BUDGET_APPROVAL = (
    "Owner 2026-11-12 ('Xem còn vấn đề gì thì sửa nốt, xong thì release') authorized finishing the remaining issues and releasing the next patch 0.1.18. "
    "Under the standing Owner authorization of 2026-10-24 (temporary release allocation, artifact-retention.md) the Coordinator records a measured 3 GiB "
    "initial project plus owned-external ceiling for the exact registered candidate-0.1.18 scope, 11 GiB shared cache unchanged, 48 MiB guard, terminal "
    "return to the default limit. It inherits no 0.1.17 budget, Setup grant, rebaseline or standing-hop policy and grants no dependency acquisition, "
    "license acceptance, deletion of user data, history or cache, validator weakening, model change or publication before Brain ACCEPT."
)
RELEASE_TASK_0118_BUDGET_APPROVAL = (
    RELEASE_TASK_0118_PREVIOUS_BUDGET_APPROVAL
    + " Measured continuation (2026-11-12, same standing authority): after extracting the two verified public baselines (0.1.17 584,299,498 B and legacy 0.1.7 "
    "515,688,819 B expanded; non-exempt checkout 389,086,351 B before them) the build/package/acceptance peak is estimated at about 3.7 GB from the 0.1.17 "
    "account (about 2.2 GB above a cleaned base plus the baselines); the ceiling is raised to 4.5 GiB (measured need plus reserve and margin), still bound to the "
    "exact candidate-0.1.18 scope and returned to the default limit at terminal cleanup. No dependency/license/user-data/history/cache/validator/model/publication authority."
)
# Release 0.1.19 (updater hotfix after public 0.1.18; NOT 0.1.9: RELEASE_TASK_019_BUDGET_ID is the historical 0.1.9 task).
RELEASE_TASK_0119_BUDGET_ID = "release-0.1.19"
RELEASE_TASK_0122_BUDGET_ID = "release-0.1.22"
RELEASE_TASK_0122_BUDGET_LIMIT_BYTES = 5500 * 1024**2
RELEASE_TASK_0122_BUDGET_APPROVAL = (
    "Owner 2026-11-19 requested release of the RenPy bundled-font fix. Under the standing 2026-10-24 "
    "temporary release allocation, exact candidate-0.1.22 uses 5500 MiB, based on the measured "
    "0.1.21 publisher peak and two verified public baselines. Maintain the 48 MiB reserve, "
    "11 GiB shared cap and terminal 1 GiB project limit. No history or user-data deletion."
)

RELEASE_TASK_0126_BUDGET_ID = "release-0.1.26"
RELEASE_TASK_0127_BUDGET_ID = "release-0.1.27"
RELEASE_TASK_0128_BUDGET_ID = "release-0.1.28"
RELEASE_TASK_0129_BUDGET_ID = "release-0.1.29"
RELEASE_TASK_0130_BUDGET_ID = "release-0.1.30"
RELEASE_TASK_0131_BUDGET_ID = "release-0.1.31"
RELEASE_TASK_0132_BUDGET_ID = "release-0.1.32"
RELEASE_TASK_0133_BUDGET_ID = "release-0.1.33"
RELEASE_TASK_0134_BUDGET_ID = "release-0.1.34"
RELEASE_TASK_0135_BUDGET_ID = "release-0.1.35"
RELEASE_TASK_0136_BUDGET_ID = "release-0.1.36"
RELEASE_TASK_0137_BUDGET_ID = "release-0.1.37"
RELEASE_TASK_0138_BUDGET_ID = "release-0.1.38"
RELEASE_TASK_0139_BUDGET_ID = "release-0.1.39"
RELEASE_TASK_0140_BUDGET_ID = "release-0.1.40"
RELEASE_TASK_0141_BUDGET_ID = "release-0.1.41"
RELEASE_TASK_0142_BUDGET_ID = "release-0.1.42"
RELEASE_TASK_0143_BUDGET_ID = "release-0.1.43"
RELEASE_TASK_0144_BUDGET_ID = "release-0.1.44"
RELEASE_TASK_0145_BUDGET_ID = "release-0.1.45"
RELEASE_TASK_0146_BUDGET_ID = "release-0.1.46"
RELEASE_TASK_0147_BUDGET_ID = "release-0.1.47"
RELEASE_TASK_0148_BUDGET_ID = "release-0.1.48"
RELEASE_TASK_0149_BUDGET_ID = "release-0.1.49"
RELEASE_TASK_0150_BUDGET_ID = "release-0.1.50"
RELEASE_TASK_0151_BUDGET_ID = "release-0.1.51"
RELEASE_TASK_0151_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0151_BUDGET_APPROVAL = (
    "Owner standing permission (AGENTS.md 2026-11-25) to release VNText patches when the mandatory gate passes and to download public baselines; one release 0.1.51: patch upgrade over an installed Ren Py patch, no menu-only patch, language switch labels. Public 0.1.50 and 0.1.7 baselines and owned cleanup follow that permission. "
    "Use 8 GiB total only under exact candidate-0.1.51, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0150_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0150_BUDGET_APPROVAL = (
    "Owner standing permission (DEV session 2026-11-25) to release VNText patches when the mandatory gate passes and to download public baselines; Brain relayed the Owner answer (fix it now) for one release 0.1.50 that makes the keeping button the highlighted default in questions that overwrite or delete, released without asking. Public 0.1.49 and 0.1.7 baselines and owned cleanup follow that permission. "
    "Use 8 GiB total only under exact candidate-0.1.50, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0149_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0149_BUDGET_APPROVAL = (
    "Owner standing permission (DEV session 2026-11-25) to release VNText patches when the mandatory gate passes and to download public baselines; Brain relayed the Owner request (chat, make 0.1.49 so that extracting again never destroys a translation) for one release 0.1.49, released without asking. Public 0.1.48 and 0.1.7 baselines and owned cleanup follow that permission. "
    "Use 8 GiB total only under exact candidate-0.1.49, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0148_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0148_BUDGET_APPROVAL = (
    "Owner standing permission (DEV session 2026-11-25) to release VNText patches when the mandatory gate passes and to download public baselines; Brain relayed the Owner request (chat 2026-12-07, fix the stale Next-step button at once) for one release 0.1.48, released without asking. Public 0.1.47 and 0.1.7 baselines and owned cleanup follow that permission. "
    "Use 8 GiB total only under exact candidate-0.1.48, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0147_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0147_BUDGET_APPROVAL = (
    "Owner standing permission (DEV session 2026-11-25) to release VNText patches when the mandatory gate passes and to download public baselines; Brain relayed the Owner request (chat 2026-12-03, all eight items of the outside UX review of 0.1.46) for one release 0.1.47, released without asking. Public 0.1.46 and 0.1.7 baselines and owned cleanup follow that permission. "
    "Use 8 GiB total only under exact candidate-0.1.47, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0146_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0146_BUDGET_APPROVAL = (
    "Owner standing permission (DEV session 2026-11-25) to release VNText patches when the mandatory gate passes and to download public baselines; Brain relayed the Owner request (chat 2026-11-30, a real bug package from app 0.1.45: Renpy patch stopped on a game font without Vietnamese letters after ~17 minutes) for one release 0.1.46, released without asking. Public 0.1.45 and 0.1.7 baselines and owned cleanup follow that permission. "
    "Use 8 GiB total only under exact candidate-0.1.46, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0145_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0145_BUDGET_APPROVAL = (
    "Owner standing permission (DEV session 2026-11-25) to release VNText patches when the mandatory gate passes and to download public baselines; Brain relayed the Owner request (chat 2026-11-29, finish what is missing of the first-use UX review) for one release 0.1.45, released without asking. Public 0.1.44 and 0.1.7 baselines and owned cleanup follow that permission. "
    "Use 8 GiB total only under exact candidate-0.1.45, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0144_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0144_BUDGET_APPROVAL = (
    "Owner standing permission (DEV session 2026-11-25) to release VNText patches when the mandatory gate passes and to download public baselines; Brain relayed the Owner request (chat 2026-11-29) to fold the outside UX review of the first Vietnamese-ization flow into the next release (one release, no extra patch releases), released without asking. Public 0.1.43 and 0.1.7 baselines and owned cleanup follow that permission. "
    "Use 8 GiB total only under exact candidate-0.1.44, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0143_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0143_BUDGET_APPROVAL = (
    "Owner standing permission (DEV session 2026-11-25) to release VNText patches when the mandatory gate passes and to download public baselines; Brain relayed the Owner report (chat 2026-11-28/29) that many sentences stay English in a patched Ren'Py game and asked to continue: a built-in Vietnamese table for the strings Ren'Py ships, released without asking. Public 0.1.42 and 0.1.7 baselines and owned cleanup follow that permission. "
    "Use 8 GiB total only under exact candidate-0.1.43, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0142_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0142_BUDGET_APPROVAL = (
    "Owner standing permission (DEV session 2026-11-25) to release VNText patches when the mandatory gate passes and to download public baselines; Brain relayed the Owner report (chat 2026-11-28) of a real Ren'Py crash from a translated line with broken markup and asked for one 0.1.42 release (markup validator, post-patch check, patch statistics, game-error report, saved bug package path) without asking. Public 0.1.41 and 0.1.7 baselines and owned cleanup follow that permission. "
    "Use 8 GiB total only under exact candidate-0.1.42, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0141_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0141_BUDGET_APPROVAL = (
    "Owner standing permission (DEV session 2026-11-25) to release VNText patches when the mandatory gate passes and to download public baselines; Brain relayed the Owner instruction (chat 2026-11-27) to handle every point of the external UX review of 0.1.39/0.1.40 (plain Vietnamese wording) in one release without asking. Public 0.1.40 and 0.1.7 baselines and owned cleanup follow that permission. "
    "Use 8 GiB total only under exact candidate-0.1.41, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0140_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0140_BUDGET_APPROVAL = (
    "Owner standing permission (DEV session 2026-11-25) to release VNText patches when the mandatory gate passes and to download public baselines; Brain relayed the Owner instruction (chat 2026-11-27) to run the games in the Desktop game folder on anonymous copies, fix every finding and release once without asking. Public 0.1.39 and 0.1.7 baselines and owned cleanup follow that permission. "
    "Use 8 GiB total only under exact candidate-0.1.40, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0139_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0139_BUDGET_APPROVAL = (
    "Owner standing permission (DEV session 2026-11-25) to release VNText patches when the mandatory gate passes and to download public baselines; Brain relayed the Owner instruction (chat 2026-11-27) to fix the external UX review of 0.1.38 (plain-language errors with fix buttons, one vocabulary, numbered steps) and release it without asking. Public 0.1.38 and 0.1.7 baselines and owned cleanup follow that permission. "
    "Use 8 GiB total only under exact candidate-0.1.39, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0138_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0138_BUDGET_APPROVAL = (
    "Owner standing permission (DEV session 2026-11-25) to release VNText patches when the mandatory gate passes and to download public baselines; Brain relayed the Owner instruction (chat 2026-11-27) to fix the external UX review of 0.1.37 (plain-language errors with fix buttons, one vocabulary, numbered steps) and release it without asking. Public 0.1.37 and 0.1.7 baselines and owned cleanup follow that permission. "
    "Use 8 GiB total only under exact candidate-0.1.38, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0137_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0137_BUDGET_APPROVAL = (
    "Owner standing permission (DEV session 2026-11-25) to release VNText patches when the mandatory gate passes and to download public baselines; Brain relayed the Owner instruction (chat 2026-11-27) to fix the external UX review of 0.1.36 (plain-language errors with fix buttons, one vocabulary, numbered steps) and release it without asking. Public 0.1.36 and 0.1.7 baselines and owned cleanup follow that permission. "
    "Use 8 GiB total only under exact candidate-0.1.37, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0136_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0136_BUDGET_APPROVAL = (
    "Owner standing permission (DEV session 2026-11-25) to release VNText patches when the mandatory gate passes and to download public baselines; Brain relayed the Owner report on 0.1.35 (CSV editor and Patch screens) and the instruction to release 0.1.36 when the gate passes. Public 0.1.35 and 0.1.7 baselines and owned cleanup follow that permission. "
    "Use 8 GiB total only under exact candidate-0.1.36, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0135_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0135_BUDGET_APPROVAL = (
    "Owner standing permission (DEV session 2026-11-25) to release VNText patches when the mandatory gate passes and to download public baselines; Brain relayed the Owner choice of a Discord report channel and the instruction to release 0.1.35 without further approval. Public 0.1.34 and 0.1.7 baselines and owned cleanup follow that permission. "
    "Use 8 GiB total only under exact candidate-0.1.35, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0134_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0134_BUDGET_APPROVAL = (
    "Owner standing permission (DEV session 2026-11-25) to release VNText patches when the mandatory gate passes and to download public baselines; Brain relayed the Owner 2026-11-26 report (RenPy native accounting mismatch after re-extraction). 0.1.34 accounts rows removed earlier as their own bucket, reconciles every native unit by identity and turns an unexplained gap into a masked PARTIAL warning; the public 0.1.33 and 0.1.7 baselines and owned cleanup follow that permission. "
    "Use 8 GiB total only under exact candidate-0.1.34, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0133_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0133_BUDGET_APPROVAL = (
    "Owner 2026-11-25 confirmed in the DEV session the release of 0.1.33 (install-journal safety: checksum, atomic fsync writes, known-state-only recovery, OS lock per game; clearer message for an upgrade patch on a restored game; CSV preview fixture fix) once the gate passes; the download of the public 0.1.32 and 0.1.7 baselines needed for the updater routes and owned cleanup follow that confirmation. "
    "Use 8 GiB total only under exact candidate-0.1.33, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0132_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0132_BUDGET_APPROVAL = (
    "Owner 2026-11-24 asked in the DEV session for the 0.1.32 safe one-step patch upgrade (build over an installed untouched VNText patch, install journal with crash recovery, resumable uninstall and clean restore) and confirmed its release; the download of the public 0.1.31 and 0.1.7 baselines and owned cleanup follow his explicit permission there. "
    "Use 8 GiB total only under exact candidate-0.1.32, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0131_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0131_BUDGET_APPROVAL = (
    "Owner 2026-11-24 asked in the DEV session for the 0.1.31 follow-up (bug report usable while the worker is busy, clear message when patching over an installed patch, game-file handle release) and confirmed its release; the download of the public 0.1.30 and 0.1.7 baselines and owned cleanup follow his explicit permission there. "
    "Use 8 GiB total only under exact candidate-0.1.31, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0130_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0130_BUDGET_APPROVAL = (
    "Owner 2026-11-23/24 asked in the DEV session for the 0.1.30 completion (OS locks for trace store and translation cache, Unity and archive structure shapes, report preview, test fixes) and confirmed its release; the download of the public 0.1.29 and 0.1.7 baselines and owned cleanup follow his explicit permission there. "
    "Use 8 GiB total only under exact candidate-0.1.30, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0129_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0129_BUDGET_APPROVAL = (
    "Owner 2026-11-23 asked for the 0.1.29 merged fix (OS file lock for the extract output, Ren-Py native block audit, anonymous structure report) and its release in the DEV session; the download of the public 0.1.28 and 0.1.7 baselines and owned cleanup follow his explicit permission there. "
    "Use 8 GiB total only under exact candidate-0.1.29, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0128_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0128_BUDGET_APPROVAL = (
    "Owner 2026-11-22 asked for the 0.1.28 hotfix (extract output lock no longer stuck on a reused pid) and release after the fix; the download of the public 0.1.27 and 0.1.7 baselines and owned cleanup follow his explicit permission in the DEV session. "
    "Use 8 GiB total only under exact candidate-0.1.28, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0127_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0127_BUDGET_APPROVAL = (
    "Owner 2026-11-22 directly authorized the 0.1.27 release (Ren'Py font size option, Unity v22+ object growth, cancel and uninstall fixes), the download of the public 0.1.26 and 0.1.7 baselines, and owned cleanup. "
    "Use 8 GiB total only under exact candidate-0.1.27, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)
RELEASE_TASK_0126_BUDGET_LIMIT_BYTES = 8 * 1024**3
RELEASE_TASK_0126_BUDGET_APPROVAL = (
    "Owner 2026-11-21 directly authorized temporary space for the 0.1.26 font, image and installer fixes, original-game QA, release and owned cleanup. "
    "Use 8 GiB total only under exact candidate-0.1.26, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
)

RELEASE_TASK_0125_BUDGET_ID = "release-0.1.25"
RELEASE_TASK_0125_BUDGET_LIMIT_BYTES = 7 * 1024**3
RELEASE_TASK_0125_BUDGET_APPROVAL = (
    "Owner 2026-11-20 directly granted 7 GiB total temporary C:/v non-exempt allocation for exact candidate-0.1.25: sequential native tests of the generalized "
    "Ren'Py font replacement on the original Dissonance and Lesson, the Unity payload on The Wrath (one shared bundle, fonts switched in place), fixes, a conditional "
    "release after the gates and owned cleanup. Keep 48 MiB reserve, shared 11 GiB, terminal 1 GiB, original data and evidence; no deletion of history or user data."
)

RELEASE_TASK_0124_BUDGET_ID = "release-0.1.24"
RELEASE_TASK_0124_PREVIOUS_BUDGET_LIMIT_BYTES = 5500 * 1024**2
RELEASE_TASK_0124_PREVIOUS_BUDGET_APPROVAL = (
    "Owner 2026-11-19 authorized temporary quota for font QA on three original game roots and release only after acceptance. "
    "5500 MiB for exact candidate-0.1.24 covers the prior measured publisher peak and sequential script-only RenPy workspaces. "
    "Keep 48 MiB reserve, shared 11 GiB, terminal 1 GiB, original data and evidence."
)
RELEASE_TASK_0124_BUDGET_LIMIT_BYTES = 8060 * 1024**2
RELEASE_TASK_0124_BUDGET_APPROVAL = (
    "Owner 2026-11-20 authorized +2.5 GiB temporary quota for exact candidate-0.1.24 (8060 MiB) so the real The Wrath text patch "
    "(a ~4 GiB data.unity3d rewrite) can be built and verified with the font adapter; preserve all data and evidence. "
    "Keep 48 MiB reserve, shared 11 GiB, terminal 1 GiB."
)

RELEASE_TASK_0123_BUDGET_ID = "release-0.1.23"
RELEASE_TASK_0123_BUDGET_LIMIT_BYTES = 5500 * 1024**2
RELEASE_TASK_0123_BUDGET_APPROVAL = (
    "Owner 2026-11-19 authorized Release 0.1.23 (RenPy generated-font payload validator fix) if the packaged RenPy create/install/uninstall gate passes. "
    "Under the standing 2026-10-24 temporary release allocation, exact candidate-0.1.23 uses 5500 MiB, based on the measured 0.1.22 publisher peak and the verified "
    "public 0.1.22 and 0.1.7 baselines. Maintain the 48 MiB reserve, 11 GiB shared cap and terminal 1 GiB project limit. No history or user-data deletion."
)

RELEASE_TASK_0121_BUDGET_ID = "release-0.1.21"
RELEASE_TASK_0121_BUDGET_LIMIT_BYTES = BUDGET_POLICY["release_0_1_21_measured_bytes"]
RELEASE_TASK_0121_BUDGET_APPROVAL = (
    "Owner 2026-11-18 explicitly authorized multi-hop updater source fixes, testing the 0.1.18 route, push and release. "
    "Under standing Owner 2026-10-24 temporary release allocation, measured6GiB for exact candidate-0.1.21: "
    "prior publish peak4671559876B plus extra018 baseline589MB, chained packages220MB and native reserve, guard48MiB. "
    "Shared11GiB unchanged; terminal1GiB; no rebaseline, extra hops, dependency acquisition or validator weakening."
)
RELEASE_TASK_0120_BUDGET_ID = "release-0.1.20"
RELEASE_TASK_0120_BUDGET_LIMIT_BYTES = BUDGET_POLICY["release_0_1_20_measured_bytes"]
RELEASE_TASK_0120_BUDGET_APPROVAL = (
    "Owner 2026-11-17 ('xem còn vấn đề gì k, k thì release') authorized review, fixes and release 0.1.20. "
    "Under standing Owner 2026-10-24 temporary release allocation, record 5 GiB for the exact candidate-0.1.20 scope: "
    "current checkout about 1 GB, public baseline payloads about 1.1 GB, build/package about 1.5 GB, sequential native acceptance about 1 GB, "
    "plus margin and unchanged 48 MiB guard. Shared 11 GiB unchanged; terminal return to normal 1 GiB. "
    "No rebaseline, additional transition hops, dependency acquisition, license acceptance, user-data deletion, history removal or validator weakening. "
    "Publication requires release gates and candidate acceptance."
)
RELEASE_TASK_0119_BUDGET_LIMIT_BYTES = BUDGET_POLICY["release_0_1_19_measured_bytes"]            # 5 GiB measured ceiling
RELEASE_TASK_0119_BUDGET_APPROVAL = (
    "Owner 2026-11-12 ('Thế push lên GitHub rồi release bản sửa luôn đi, test kỹ updater cho hết lỗi vòng lặp rồi dọn dẹp') authorized publishing the updater "
    "hotfix 0.1.19. Under the standing Owner authorization of 2026-10-24 (temporary release allocation, artifact-retention.md) the Coordinator records a measured "
    "5 GiB project ceiling for the exact registered candidate-0.1.19 scope (public 0.1.18, 0.1.17 and legacy 0.1.7 baselines expanded for the route/chain proofs, "
    "build, package and actual-package updater runs), 11 GiB shared cache unchanged, 48 MiB guard, terminal return to the default limit. It inherits no 0.1.17/0.1.18 "
    "budget, Setup grant, rebaseline or standing-hop policy and grants no dependency acquisition beyond the pinned locks, license acceptance, deletion of user data, "
    "history or cache, validator weakening, model change or publication before Brain ACCEPT."
)
RELEASE_TASK_0117_PREVIOUS_BUDGET_LIMIT_BYTES = 6400 * 1024 ** 2          # 6.25 GiB, recorded in every epoch before the native full-resource run
RELEASE_TASK_0117_BUDGET_LIMIT_BYTES = BUDGET_POLICY["release_0_1_17_base_bytes"]
RELEASE_TASK_0117_PREVIOUS_BUDGET_APPROVAL = (
    "Owner 2026-11-05 requested whole-game verification and 'nếu có vấn đề thì sửa trên 0.1.17', then requested the scoped UI/installer fixes. "
    "Under the standing measured release-allocation authority, preserve the 6.25 GiB project plus owned-external ceiling and 11 GiB shared cache. "
    "Existing project is about 4.36 GB including protected history; sequential build/package needs about 2.2 GB above a cleaned base. "
    "This account permits only the registered candidate-0.1.17 task after a legitimate epoch is activated. It grants no rebaseline, extra hop, "
    "guard waiver, model change or publication before whole-game and Brain acceptance. Terminal protected history stays REVIEW_REQUIRED."
)
RELEASE_TASK_0117_BUDGET_APPROVAL = (
    RELEASE_TASK_0117_PREVIOUS_BUDGET_APPROVAL
    + " Owner 2026-11-09 then answered 'Cho phép 6,75 GiB, kiểm trọn Setup' to the concrete request to raise the project plus owned-external ceiling "
    "from 6.25 GiB to 6.75 GiB TEMPORARILY, for the exact native Setup run with the real Ren'Py SDK download (measured install peak 1,102,989,383 B), "
    "keeping the 48 MiB guard and the 11 GiB shared cache unchanged, preserving the Owner's install and data, with no release, version, tag or push. "
    "The ceiling returns to 6.25 GiB after that run's cleanup."
)
RELEASE_TASK_0116_BUDGET_LIMIT_BYTES = 6400 * 1024 ** 2  # 6.25 GiB, measured below; Brain/Owner confirm before the first allocation
# Historical Setup-only approval remains verifiable, but is never the active profile.
RELEASE_TASK_0117_CLOSED_SETUP_APPROVAL = RELEASE_TASK_0117_BUDGET_APPROVAL
RELEASE_TASK_0117_BUDGET_APPROVAL = RELEASE_TASK_0117_PREVIOUS_BUDGET_APPROVAL
RELEASE_TASK_0116_BUDGET_APPROVAL = (
    "Owner 2026-11-02 answered 'nghiệm thu đi, xử lý nốt các vấn đề tồn đọng rồi release' and authorized version 0.1.16 (next patch after the "
    "immutable public 0.1.15), its Setup/updater validation and publication only after Brain ACCEPT. The DEV 3.25 GiB expansion is not inherited "
    "and neither is the 11 GiB of 0.1.15. DEV measured: 3.07 GiB existing non-exempt (3,292,380,983 B at the DEV build), about 0.06 GiB for two "
    "ordinary epoch hops, about 0.75 GiB for the verified public 0.1.15 baseline (Setup 222.5 MB plus unpacked tree), about 0.3 GiB for the "
    "candidate build/package and about 1.5 GiB of isolated Setup/updater validation copies at peak, plus a 0.5 GiB reserve: a temporary "
    "6.25 GiB non-exempt ceiling for the exact registered candidate-0.1.16. Terminal cleanup returns to at most 1 GiB, shared .dev-env stays at "
    "most 6 GiB, and all history, cache and user data are preserved (protected history that cannot be removed is reported REVIEW_REQUIRED, "
    "never waived or redefined). No epoch rebaseline authority of an earlier release is inherited."
)
RELEASE_TASK_015_BUDGET_LIMIT_BYTES = 11 * 1024 ** 3
RELEASE_TASK_015_BUDGET_APPROVAL = (
    "Owner 2026-11-01 answered 'Cho phép, lên 0.1.15 rồi kiểm Setup/updater và release luôn đi. Xong nhớ clean up. đừng dừng lại cho đến khi release' "
    "and authorized version 0.1.15, its Setup/updater validation, publication after Brain ACCEPT, post-publication readback and owned cleanup. "
    "Under the standing 2026-10-24 measured release-allocation authorization (start at 3 GiB, raise to the measured need plus reserve), the "
    "coordinator records a temporary 11 GiB non-exempt ceiling for the exact registered candidate-0.1.15 after a complete 146k-entry inventory "
    "measured 7.83 GiB of existing non-exempt history and baselines (the verified public baseline trees kept for the supported direct updater "
    "routes), the new 0.1.14 predecessor baseline tree needs about 0.5 GiB, the candidate build/package about 0.3 GiB and the isolated "
    "Setup/updater validation copies about 1.5 GiB at peak; the 3 GiB start cannot hold the existing history. Terminal cleanup returns to at most "
    "1 GiB, shared .dev-env stays at most 6 GiB, and all history, cache and user data are preserved (protected history that cannot be removed "
    "is reported REVIEW_REQUIRED, never waived or redefined). No epoch rebaseline authority of an earlier release is inherited."
)
# Wording recorded in the epochs created before the terminal-cleanup sentence was restored to the canonical "at most 1 GiB" rule; the same
# 11 GiB measured ceiling, accepted only so those already recorded epochs stay verifiable.
RELEASE_TASK_015_PREVIOUS_BUDGET_APPROVAL = (
    "Owner 2026-11-01 answered 'Cho phép, lên 0.1.15 rồi kiểm Setup/updater và release luôn đi. Xong nhớ clean up. đừng dừng lại cho đến khi release' "
    "and authorized version 0.1.15, its Setup/updater validation, publication after Brain ACCEPT, post-publication readback and owned cleanup. "
    "Under the standing 2026-10-24 measured release-allocation authorization (start at 3 GiB, raise to the measured need plus reserve), the "
    "coordinator records a temporary 11 GiB non-exempt ceiling for the exact registered candidate-0.1.15 after a complete 146k-entry inventory "
    "measured 7.83 GiB of existing non-exempt history and baselines (the verified public baseline trees kept for the supported direct updater "
    "routes), the new 0.1.14 predecessor baseline tree needs about 0.5 GiB, the candidate build/package about 0.3 GiB and the isolated "
    "Setup/updater validation copies about 1.5 GiB at peak; the 3 GiB start cannot hold the existing history. Terminal cleanup returns to the "
    "pre-release level, shared .dev-env stays at most 6 GiB, and all history, cache and user data are preserved. No epoch rebaseline authority "
    "of an earlier release is inherited."
)

RELEASE_TASK_012_INITIAL_BUDGET_LIMIT_BYTES = 3 * 1024 ** 3
RELEASE_TASK_012_INITIAL_BUDGET_APPROVAL = RELEASE_TASK_012_BUDGET_APPROVAL
RELEASE_TASK_012_BUDGET_LIMIT_BYTES = 5 * 1024 ** 3
RELEASE_TASK_012_EXPANDED_BUDGET_APPROVAL = (
    "Owner 2026-10-25 authorized completion and publication of release-0.1.12. "
    "Under the standing 2026-10-24 measured release-allocation authorization, "
    "the coordinator records a temporary 5 GiB non-exempt ceiling for the exact "
    "registered candidate-0.1.12 after a complete 104598-entry inventory measured "
    "3618657975 bytes with the four official updater baselines; the initial 3 GiB "
    "ceiling was insufficient. Terminal cleanup returns to at most 1 GiB, shared "
    ".dev-env stays at most 6 GiB, and all history, cache and user data are preserved."
)

DEV_RESOURCES_TASK_ID = "dev-resources-0.1.15"
DEV_RESOURCES_BUDGET_APPROVAL = "Owner call_d07908f4c24b4411b3e2a35c409d6634: Cho phép, hoàn tất gate và app DEV; one no-delete metadata rebaseline and a separate DEV scope, 3 GiB, SDK/OCR/green-style batch only; CAS/rollback/eight hops unchanged, preserve user data, no push/release."
DEV_RESOURCES_REBASELINE_ID = "call_d07908f4c24b4411b3e2a35c409d6634"
# Owner-approved temporary expansion of the SAME dev-resources-0.1.15 scope (2026-11-02).  The earlier 3 GiB record stays a valid previous record
# so every existing epoch remains verifiable; no rebaseline, hop-limit, CAS, rollback or validator change is implied.
DEV_RESOURCES_PREVIOUS_BUDGET_LIMIT_BYTES = 3 * 1024 ** 3
DEV_RESOURCES_BUDGET_LIMIT_BYTES = 3328 * 1024 ** 2  # 3.25 GiB
DEV_RESOURCES_EXPANDED_BUDGET_APPROVAL_ID = "call_d1d6fdd910bb432e837ee4298665b833"
DEV_RESOURCES_EXPANDED_BUDGET_APPROVAL = (
    "Owner call_d1d6fdd910bb432e837ee4298665b833 answered 'Cho phép 3,25 GiB, hoàn tất gate và app DEV': temporary total non-exempt budget of "
    "3.25 GiB for dev-resources-0.1.15 / DEV_RUN/resources-dev15 ONLY, for the prepared source 51105bd (scoped patch, OCR skew proof, UI catalog) plus "
    "the pending lock-fix validation gate and ONE local DEV build. No new rebaseline, no ninth hop, no CAS/rollback/validator relaxation, no necessary "
    "user/evidence deletion, no push/release/version change."
)
# Second, independent single-use authority for the same DEV task (the first chain ended after the eighth ordinary hop).  The Owner's DIRECT reply
# is recorded verbatim; it never reuses the first DEV grant, which stays consumed.
DEV_RESOURCES_REBASELINE_ID_2 = "call_b9ffa8fad6e54e7ca17ff1e9e5f6480f"
DEV_RESOURCES_REBASELINE_APPROVAL_2 = (
    "Owner call_b9ffa8fad6e54e7ca17ff1e9e5f6480f answered 'Cho phép một lần rebaseline và hoàn tất app DEV', authorizing ONE additional no-delete "
    "dev-resources-0.1.15 epoch metadata rebaseline, bounded to the prepared source e7d479354c09a10adeea844716803ff767afc7e5 and its "
    "authority/focused-prerequisite descendants, the focused Ren'Py archive/dynamic/protocol/WPF-severity gates and ONE local DEV rebuild of "
    "DEV_RUN/resources-dev15 inside the temporary 3 GiB scope. No push, release, tag or version change. The first DEV grant and every earlier approval "
    "remain consumed; full chain history/CAS/inventory/rollback/clean-source/no-writer guards, the eight-hop limit and the approval-history depth bound "
    "are unchanged; no history or user data is deleted and no validator or protection is relaxed."
)

RELEASE_TASK_0116_REBASELINE_ID = "call_e90de61d52e64bfe9839197a3ffef14d"
RELEASE_TASK_0116_REBASELINE_APPROVAL = (
    "Owner call_e90de61d52e64bfe9839197a3ffef14d answered 'Cho phép một lần rebaseline và tiếp tục hoàn tất', authorizing ONE no-delete "
    "release-0.1.16 epoch metadata rebaseline for prepared source ac8c84137058f6f21b82840b7885f17ec23a1a43 and its authority/focused-prerequisite "
    "descendants, to finish the gate, build the app and validate the declared game copy. Keep the current scope/budget, CAS, rollback, complete "
    "history verification, clean-source/no-writer protections and ordinary eight-hop limit. No user-data deletion, model change or push/release "
    "before acceptance; all earlier single-use approvals remain consumed."
)

RELEASE_TASK_0116_REBASELINE_ID_2 = "owner-20261105-af0d059"
RELEASE_TASK_0116_REBASELINE_APPROVAL_2 = (
    "Owner 2026-11-05 answered 'Cho phép rebaseline một lần cho af0d059, giữ nguyên scope và ngân sách. Làm tiếp cho xong, kiểm đạt rồi release luôn, "
    "đừng dừng hỏi lại từng bước.', authorizing ONE additional no-delete release-0.1.16 epoch metadata rebaseline from epoch-20261104-setup-f7b6cfc "
    "for prepared source af0d059fb396e6d607b8a918ebed3f6c676d1713 and its authority descendants. Keep the release-0.1.16 scope and 6.25 GiB cap and the "
    "shared 11 GiB cache cap unchanged, plus CAS, rollback, complete history verification, clean-source/no-writer protections and the ordinary "
    "eight-hop limit. No user-data deletion, no model change, no push/tag/release before Brain acceptance; call_e90de61d52e64bfe9839197a3ffef14d "
    "and every earlier single-use approval remain consumed."
)


RELEASE_TASK_0150_REBASELINE_ID = "owner-direct-20261208-rebaseline-release050-c4d5864"
RELEASE_TASK_0150_REBASELINE_PREPARED_SHA = "c4d5864cd70dfe7646c9796e0ca0a4c3880e10c2"
RELEASE_TASK_0150_REBASELINE_APPROVAL = (
    "Owner 2026-12-08 wrote in the DEV session that they allow deleting the old writer lock and ONE registry rebaseline for 0.1.50: ONE no-delete metadata "
    "rebaseline of the registry epoch from the exhausted chain (active epoch-20261207-091-release049 at 16e068fd9c798c19b26f05178069706e51d29cd7) to the "
    "registered release-0.1.50 task, for source c4d5864cd70dfe7646c9796e0ca0a4c3880e10c2 or its descendants, to build, verify and publish 0.1.50. Retain the 8 GiB "
    "project cap, 11 GiB shared cap, no user-data or history deletion and no guard relaxation. This single-use authority is consumed by the first applied rebaseline."
)
RELEASE_TASK_0141_REBASELINE_ID = "owner-direct-20261128-rebaseline-release041-927eff0"
RELEASE_TASK_0141_REBASELINE_PREPARED_SHA = "927eff0427f71788636ede657f2544ab8a9e500e"
RELEASE_TASK_0141_REBASELINE_APPROVAL = (
    "Owner 2026-11-28 answered 'Cho phép' in the DEV session to the concrete request for ONE no-delete metadata rebaseline of the registry epoch from the "
    "exhausted chain (active epoch-20261127-082-release040 at 5d370f24549a65bde7762663e90ae4896b7ebc9c) to the registered release-0.1.41 task, for source "
    "927eff0427f71788636ede657f2544ab8a9e500e or its descendants, to build, verify and publish 0.1.41. Retain the 8 GiB project cap, 11 GiB shared cap, "
    "no user-data or history deletion and no guard relaxation. This single-use authority is consumed by the first applied rebaseline."
)
RELEASE_TASK_0133_REBASELINE_ID = "owner-direct-20261125-rebaseline-release033-2a48797"
RELEASE_TASK_0133_REBASELINE_PREPARED_SHA = "2a48797c79ffb95d70e7f1095bf1885f945ea44d"
RELEASE_TASK_0133_REBASELINE_APPROVAL = (
    "Owner 2026-11-25 answered 'Cho phép' in the DEV session to the concrete request for ONE no-delete metadata rebaseline of the registry epoch from the "
    "exhausted chain (active epoch-20261125-073-release033 at 4179614) to the registered release-0.1.33 task, for source "
    "2a48797c79ffb95d70e7f1095bf1885f945ea44d or its descendants, to build, verify and publish 0.1.33. Retain the 8 GiB project cap, 11 GiB shared cap, "
    "no user-data or history deletion and no guard relaxation. This single-use authority is consumed by the first applied rebaseline."
)

RELEASE_TASK_0127_REBASELINE_ID = "owner-direct-20261122-rebaseline-release027-7803d9a"
RELEASE_TASK_0127_REBASELINE_PREPARED_SHA = "7803d9ad72f0be430dfe69ea3577c814e23fb379"
RELEASE_TASK_0127_REBASELINE_APPROVAL = (
    "Owner 2026-11-22 answered 'Cho phép' to the concrete request for ONE no-delete metadata rebaseline of the registry epoch from the exhausted "
    "release-0.1.26 chain (active epoch-20261121-064-release026) to the registered release-0.1.27 task, for prepared source "
    "7803d9ad72f0be430dfe69ea3577c814e23fb379 or its descendants, to build, verify and publish 0.1.27. Retain the 8 GiB project cap, 11 GiB shared cap, "
    "no user-data or history deletion and no guard relaxation. This single-use authority is consumed by the first applied rebaseline."
)


RELEASE_TASK_0117_REBASELINE_ID = "owner-20261105-091e367-017"
RELEASE_TASK_0117_REBASELINE_APPROVAL = (
    "Owner 2026-11-05 answered 'cho phép' to Brain's concrete request for ONE metadata rebaseline and scope transition to 0.1.17 for prepared "
    "source 091e367d0f35cd28e010b19fe0c32701450b4ac3, to run gates, build and verify the original game. The request retained 6.25 GiB project/owned "
    "external and 11 GiB shared caps, no user-data deletion or guard relaxation. This single-use authority permits the exhausted 0.1.16 epoch "
    "to transition to the registered release-0.1.17 task at that source or focused prerequisite descendants. Preserve all prior epochs, CAS, "
    "rollback, lineage verification, cycle detection and the ordinary eight-hop bound. No publication before whole-game/Brain acceptance."
)

RELEASE_TASK_0117_REBASELINE_ID_2 = "owner-20261106-b895c68-017"
RELEASE_TASK_0117_REBASELINE_PREPARED_SHA = "b895c6880f44ce8f9400555ac3d38125458fd0b1"
RELEASE_TASK_0117_REBASELINE_APPROVAL_2 = (
    "Owner 2026-11-06 answered 'cho phép' to Brain's concrete request for ONE metadata rebaseline for prepared source "
    "b895c6880f44ce8f9400555ac3d38125458fd0b1 (the scoped-review Patch fix found by the native run), in the same release-0.1.17 scope with the same "
    "6.25 GiB project plus all owned C:/vnrg and 11 GiB shared caps, to run gates, rebuild and native/original-game verification; release only after Brain "
    "ACCEPT. This single-use authority permits the exhausted release-0.1.17 epoch to rebaseline to that source or its focused authority/checkpoint "
    "descendants. Preserve CAS, rollback, full history, cycle detection and the ordinary eight-hop bound; no validator waiver and no user-data deletion. "
    "Earlier grants remain consumed."
)

RELEASE_TASK_0119_REBASELINE_ID = "owner-20261113-cba2a80-019"
RELEASE_TASK_0119_REBASELINE_PREPARED_SHA = "cba2a806fe111fb889267a363decad1d7f96904f"
RELEASE_TASK_0119_REBASELINE_APPROVAL = (
    "Owner 2026-11-13 answered 'cho phep' to Root's concrete request 'Cho phép một lần rebaseline cho cba2a80, giữ nguyên scope/ngân sách, để build lại, kiểm "
    "nốt rồi push/release và dọn?' (docs/RELEASE_0.1.19_REBASELINE_PLAN.md), authorizing ONE no-delete release-0.1.19 epoch metadata rebaseline from "
    "epoch-20261112-035-release019 for prepared source cba2a806fe111fb889267a363decad1d7f96904f (OCR English catalog entry and focused test-harness fixes) and its "
    "authority/checkpoint/focused-prerequisite descendants. Keep the release-0.1.19 scope, the 5 GiB project cap, the shared 11 GiB cache cap and the 48 MiB guard "
    "unchanged, plus CAS, rollback, complete history verification, clean-source/no-writer protections and the ordinary eight-hop limit. No user-data deletion, "
    "no model change, no push/tag/release before Brain acceptance; every earlier single-use approval remains consumed."
)

RELEASE_TASK_0124_REBASELINE_ID = "owner-direct-20261120-rebaseline-release024-eee4f20"
RELEASE_TASK_0124_REBASELINE_PREPARED_SHA = "eee4f209c148895909f6e332da2431c2b0217ce8"
RELEASE_TASK_0124_REBASELINE_APPROVAL = (
    "Owner 2026-11-20 granted, directly, ONE one-shot no-delete epoch metadata rebaseline for release-0.1.24 from epoch-20261120-054-release024 for prepared "
    "source eee4f209c148895909f6e332da2431c2b0217ce8 and its descendants in this release-0.1.24 batch (Unity read-back memory/report-channel fix). Keep the "
    "candidate-0.1.24 scope and 8060 MiB budget, 11 GiB shared and 48 MiB guard; preserve complete history, user data, receipts, CAS, source lineage, "
    "rollback/readback, clean-source/no-writer protections and the ordinary eight-hop bound. No validator weakening, deletion or reuse of this single-use approval."
)
RELEASE_TASK_0121_REBASELINE_ID = "call_2d1757edade2431a9fd3eceeb2be54c4"
RELEASE_TASK_0121_REBASELINE_PREPARED_SHA = "106ba4a22d8319dcd09afcae01f59e37e5b20264"
RELEASE_TASK_0121_REBASELINE_APPROVAL = (
    "Owner 2026-11-18 answered 'Cho phép rebaseline batch 0.1.21' to call_2d1757edade2431a9fd3eceeb2be54c4: ONE no-delete epoch metadata rebaseline "
    "from epoch-20261118-045-release021 for prepared source106ba4a22d8319dcd09afcae01f59e37e5b20264 and focused fixes in this release-0.1.21 batch. "
    "Keep candidate-0.1.21 scope,6GiB project,11GiB shared and48MiB guard; preserve complete history, user data, CAS, source lineage, rollback/readback, "
    "clean-source/no-writer protections and ordinary eight-hop bound. No product-validator weakening, deletion or inherited reuse of this single-use approval. "
    "Push/release remain subject to candidate acceptance already authorized by Owner."
)

# Standing same-scope metadata continuity (Owner 2026-11-07, via the authorized PM thread: "bao no di").  It replaces the numeric approval quota of eight
# ordinary hops for the ALREADY authorized task/scope/budget only; it is not 8 -> 100 and it grants no new task, scope, budget, right, publication, model
# or game authority.  Every transition is still an exact-CAS, clean strict-descendant, no-writer, rollback/readback-proven step; the hop number is
# provenance only.  The depth bound below is a RESOURCE bound with its own reason; it is never an approval counter or a grant reset.
STANDING_TRANSITION_POLICY_ID = "standing-same-scope-continuity-20261107"
STANDING_TRANSITION_POLICY_TASKS = (RELEASE_TASK_0117_BUDGET_ID,)
STANDING_TRANSITION_POLICY_TEXT = (
    "Owner 2026-11-07 (authorized PM thread 01a16897-90b1-7ea3-8eb6-ee9babb3a1f4) answered 'bao no di': automatic metadata continuity for the SAME already "
    "authorized task, scope and budget (release-0.1.17, 6.25 GiB project plus all owned C:/vnrg, 11 GiB shared) without an ordinary-hop approval quota. "
    "Exact expected epoch and full-manifest CAS, clean strict-descendant source, no other writer, continuity of task/scope/budget/authority, inventory, "
    "path/junction/protected/active-consumer checks, rollback and readback, cycle/malformed/full-history validation all still hold. Not a budget increase, "
    "new scope or task, user-data deletion, validator waiver, publication, model or game authority; whole-game verification and Brain ACCEPT still required."
)
EPOCH_CHAIN_RESOURCE_BOUND = 4096


def _task_scope_path(root, task_id, version):
    return (root / "DEV_RUN/resources-dev15").resolve() if task_id == DEV_RESOURCES_TASK_ID else (root / "RELEASE_RUN" / f"candidate-{version}").resolve()


def _rebaseline_prior_task_allowed(previous_task, target_task, authorization_id):
    return previous_task == target_task or (authorization_id == RELEASE_TASK_0150_REBASELINE_ID and previous_task == RELEASE_TASK_0149_BUDGET_ID and target_task == RELEASE_TASK_0150_BUDGET_ID) or (authorization_id == RELEASE_TASK_0141_REBASELINE_ID and previous_task == RELEASE_TASK_0140_BUDGET_ID and target_task == RELEASE_TASK_0141_BUDGET_ID) or (authorization_id == RELEASE_TASK_0133_REBASELINE_ID and previous_task == RELEASE_TASK_0133_BUDGET_ID and target_task == RELEASE_TASK_0133_BUDGET_ID) or (authorization_id == RELEASE_TASK_0127_REBASELINE_ID and previous_task == RELEASE_TASK_0126_BUDGET_ID and target_task == RELEASE_TASK_0127_BUDGET_ID) or (authorization_id == DEV_RESOURCES_REBASELINE_ID and previous_task == RELEASE_TASK_015_BUDGET_ID and target_task == DEV_RESOURCES_TASK_ID) or (
        authorization_id == RELEASE_TASK_0117_REBASELINE_ID and previous_task == RELEASE_TASK_0116_BUDGET_ID and target_task == RELEASE_TASK_0117_BUDGET_ID)

def _rebaseline_versions_match(previous_sha, target_sha, target_version, authorization_id):
    if authorization_id == RELEASE_TASK_0150_REBASELINE_ID:
        return (target_version == "0.1.50" and _git_version_at(previous_sha) == "0.1.49"
                and _git_version_at(target_sha) == "0.1.50"
                and _git_is_ancestor(RELEASE_TASK_0150_REBASELINE_PREPARED_SHA, target_sha))
    if authorization_id == RELEASE_TASK_0141_REBASELINE_ID:
        return (target_version == "0.1.41" and _git_version_at(previous_sha) == "0.1.40"
                and _git_version_at(target_sha) == "0.1.41"
                and _git_is_ancestor(RELEASE_TASK_0141_REBASELINE_PREPARED_SHA, target_sha))
    if authorization_id == RELEASE_TASK_0133_REBASELINE_ID:
        return (target_version == "0.1.33" and _git_version_at(previous_sha) == "0.1.33"
                and _git_version_at(target_sha) == "0.1.33"
                and _git_is_ancestor(RELEASE_TASK_0133_REBASELINE_PREPARED_SHA, target_sha))
    if authorization_id == RELEASE_TASK_0127_REBASELINE_ID:
        return (target_version == "0.1.27" and _git_version_at(previous_sha) == "0.1.26"
                and _git_version_at(target_sha) == "0.1.27"
                and _git_is_ancestor(RELEASE_TASK_0127_REBASELINE_PREPARED_SHA, target_sha))
    if authorization_id == RELEASE_TASK_0124_REBASELINE_ID:
        return (target_version == "0.1.24" and _git_version_at(previous_sha) == "0.1.24"
                and _git_version_at(target_sha) == "0.1.24"
                and _git_is_ancestor(RELEASE_TASK_0124_REBASELINE_PREPARED_SHA, target_sha))
    if authorization_id == RELEASE_TASK_0121_REBASELINE_ID:
        return (target_version == "0.1.21" and _git_version_at(previous_sha) == "0.1.21"
                and _git_version_at(target_sha) == "0.1.21"
                and _git_is_ancestor(RELEASE_TASK_0121_REBASELINE_PREPARED_SHA, target_sha))
    if authorization_id == RELEASE_TASK_0117_REBASELINE_ID_2:
        return (target_version == "0.1.17" and _git_version_at(previous_sha) == "0.1.17"
                and _git_version_at(target_sha) == "0.1.17"
                and _git_is_ancestor(RELEASE_TASK_0117_REBASELINE_PREPARED_SHA, target_sha))
    if authorization_id == RELEASE_TASK_0117_REBASELINE_ID:
        return (target_version == "0.1.17" and _git_version_at(previous_sha) == "0.1.16"
                and _git_version_at(target_sha) == "0.1.17"
                and _git_is_ancestor("091e367d0f35cd28e010b19fe0c32701450b4ac3", target_sha))
    if authorization_id == RELEASE_TASK_0119_REBASELINE_ID:
        return (target_version == "0.1.19" and _git_version_at(previous_sha) == "0.1.19"
                and _git_version_at(target_sha) == "0.1.19"
                and _git_is_ancestor(RELEASE_TASK_0119_REBASELINE_PREPARED_SHA, target_sha))
    return _git_version_at(previous_sha) == target_version and _git_version_at(target_sha) == target_version


def _release_budget_spec(task_id: str | None = None) -> tuple[str, str, str]:
    task_id = task_id or str(os.environ.get("VNTEXT_RELEASE_TASK_ID") or "").strip() or RELEASE_TASK_BUDGET_ID
    if task_id == DEV_RESOURCES_TASK_ID:
        return task_id, "0.1.15", DEV_RESOURCES_EXPANDED_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_010_BUDGET_ID:
        return task_id, "0.1.10", RELEASE_TASK_010_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_011_BUDGET_ID:
        return task_id, "0.1.11", RELEASE_TASK_011_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_012_BUDGET_ID:
        return task_id, "0.1.12", RELEASE_TASK_012_EXPANDED_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_013_BUDGET_ID:
        return task_id, "0.1.13", RELEASE_TASK_013_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0126_BUDGET_ID:
        return task_id, "0.1.26", RELEASE_TASK_0126_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0127_BUDGET_ID:
        return task_id, "0.1.27", RELEASE_TASK_0127_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0128_BUDGET_ID:
        return task_id, "0.1.28", RELEASE_TASK_0128_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0129_BUDGET_ID:
        return task_id, "0.1.29", RELEASE_TASK_0129_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0130_BUDGET_ID:
        return task_id, "0.1.30", RELEASE_TASK_0130_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0131_BUDGET_ID:
        return task_id, "0.1.31", RELEASE_TASK_0131_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0132_BUDGET_ID:
        return task_id, "0.1.32", RELEASE_TASK_0132_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0133_BUDGET_ID:
        return task_id, "0.1.33", RELEASE_TASK_0133_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0134_BUDGET_ID:
        return task_id, "0.1.34", RELEASE_TASK_0134_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0135_BUDGET_ID:
        return task_id, "0.1.35", RELEASE_TASK_0135_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0136_BUDGET_ID:
        return task_id, "0.1.36", RELEASE_TASK_0136_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0137_BUDGET_ID:
        return task_id, "0.1.37", RELEASE_TASK_0137_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0138_BUDGET_ID:
        return task_id, "0.1.38", RELEASE_TASK_0138_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0139_BUDGET_ID:
        return task_id, "0.1.39", RELEASE_TASK_0139_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0140_BUDGET_ID:
        return task_id, "0.1.40", RELEASE_TASK_0140_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0141_BUDGET_ID:
        return task_id, "0.1.41", RELEASE_TASK_0141_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0142_BUDGET_ID:
        return task_id, "0.1.42", RELEASE_TASK_0142_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0143_BUDGET_ID:
        return task_id, "0.1.43", RELEASE_TASK_0143_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0144_BUDGET_ID:
        return task_id, "0.1.44", RELEASE_TASK_0144_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0145_BUDGET_ID:
        return task_id, "0.1.45", RELEASE_TASK_0145_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0146_BUDGET_ID:
        return task_id, "0.1.46", RELEASE_TASK_0146_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0147_BUDGET_ID:
        return task_id, "0.1.47", RELEASE_TASK_0147_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0148_BUDGET_ID:
        return task_id, "0.1.48", RELEASE_TASK_0148_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0149_BUDGET_ID:
        return task_id, "0.1.49", RELEASE_TASK_0149_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0150_BUDGET_ID:
        return task_id, "0.1.50", RELEASE_TASK_0150_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0151_BUDGET_ID:
        return task_id, "0.1.51", RELEASE_TASK_0151_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0125_BUDGET_ID:
        return task_id, "0.1.25", RELEASE_TASK_0125_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0124_BUDGET_ID:
        return task_id, "0.1.24", RELEASE_TASK_0124_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0123_BUDGET_ID:
        return task_id, "0.1.23", RELEASE_TASK_0123_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0122_BUDGET_ID:
        return task_id, "0.1.22", RELEASE_TASK_0122_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0121_BUDGET_ID:
        return task_id, "0.1.21", RELEASE_TASK_0121_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0120_BUDGET_ID:
        return task_id, "0.1.20", RELEASE_TASK_0120_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0119_BUDGET_ID:
        return task_id, "0.1.19", RELEASE_TASK_0119_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0118_BUDGET_ID:
        return task_id, "0.1.18", RELEASE_TASK_0118_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0117_BUDGET_ID:
        return task_id, "0.1.17", RELEASE_TASK_0117_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_0116_BUDGET_ID:
        return task_id, "0.1.16", RELEASE_TASK_0116_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_015_BUDGET_ID:
        return task_id, "0.1.15", RELEASE_TASK_015_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_014_BUDGET_ID:
        return task_id, "0.1.14", RELEASE_TASK_014_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_019_BUDGET_ID:
        return task_id, "0.1.9", RELEASE_TASK_019_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_018_BUDGET_ID:
        return task_id, "0.1.8", RELEASE_TASK_018_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_017_BUDGET_ID:
        return task_id, "0.1.7", RELEASE_TASK_017_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_016_BUDGET_ID:
        return task_id, "0.1.6", RELEASE_TASK_016_BUDGET_APPROVAL
    if task_id == RELEASE_TASK_BUDGET_ID:
        return task_id, "0.1.5", RELEASE_TASK_BUDGET_APPROVAL
    raise ValueError("unsupported temporary release task budget")


def _transition_is_standing(transition) -> bool:
    """True when the transition record carries the standing same-scope marker (validated separately and strictly)."""

    return isinstance(transition, dict) and isinstance(transition.get("standing_policy"), dict)


def _standing_budget_identity(budget) -> tuple:
    if not isinstance(budget, dict):
        return ()
    return (budget.get("task_id"), budget.get("limit_bytes"), budget.get("scope_path"), budget.get("terminal_limit_bytes"), budget.get("owner_approval"))


def _standing_policy_applies(previous_budget, new_budget) -> bool:
    """Same already-authorized task, scope path, limit and approval; any change needs an explicit Owner authority instead."""

    identity = _standing_budget_identity(new_budget)
    return bool(identity) and identity[0] in STANDING_TRANSITION_POLICY_TASKS and identity == _standing_budget_identity(previous_budget)


def _standing_policy_record_valid(transition: dict, previous_epoch: dict, new_budget, task_id: str) -> bool:
    record = transition.get("standing_policy")
    ordinal = record.get("ordinal") if isinstance(record, dict) else None
    return (
        isinstance(record, dict)
        and record.get("id") == STANDING_TRANSITION_POLICY_ID
        and record.get("text") == STANDING_TRANSITION_POLICY_TEXT
        and isinstance(ordinal, int) and not isinstance(ordinal, bool) and ordinal >= 1          # provenance only, never compared with a limit
        and task_id in STANDING_TRANSITION_POLICY_TASKS
        and _standing_policy_applies(previous_epoch.get("release_task_budget"), new_budget)
    )


def _epoch_transition_tasks_compatible(previous_task_id: str, target_task_id: str) -> bool:
    """Allow same-release continuation and the Owner-authorized 0.1.12 -> 0.1.13 and 0.1.13 -> 0.1.14 handoffs."""

    return (previous_task_id == RELEASE_TASK_0150_BUDGET_ID and target_task_id == RELEASE_TASK_0151_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0149_BUDGET_ID and target_task_id == RELEASE_TASK_0150_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0148_BUDGET_ID and target_task_id == RELEASE_TASK_0149_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0147_BUDGET_ID and target_task_id == RELEASE_TASK_0148_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0146_BUDGET_ID and target_task_id == RELEASE_TASK_0147_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0145_BUDGET_ID and target_task_id == RELEASE_TASK_0146_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0144_BUDGET_ID and target_task_id == RELEASE_TASK_0145_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0143_BUDGET_ID and target_task_id == RELEASE_TASK_0144_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0142_BUDGET_ID and target_task_id == RELEASE_TASK_0143_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0141_BUDGET_ID and target_task_id == RELEASE_TASK_0142_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0140_BUDGET_ID and target_task_id == RELEASE_TASK_0141_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0139_BUDGET_ID and target_task_id == RELEASE_TASK_0140_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0138_BUDGET_ID and target_task_id == RELEASE_TASK_0139_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0137_BUDGET_ID and target_task_id == RELEASE_TASK_0138_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0136_BUDGET_ID and target_task_id == RELEASE_TASK_0137_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0135_BUDGET_ID and target_task_id == RELEASE_TASK_0136_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0134_BUDGET_ID and target_task_id == RELEASE_TASK_0135_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0133_BUDGET_ID and target_task_id == RELEASE_TASK_0134_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0132_BUDGET_ID and target_task_id == RELEASE_TASK_0133_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0131_BUDGET_ID and target_task_id == RELEASE_TASK_0132_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0130_BUDGET_ID and target_task_id == RELEASE_TASK_0131_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0129_BUDGET_ID and target_task_id == RELEASE_TASK_0130_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0128_BUDGET_ID and target_task_id == RELEASE_TASK_0129_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0127_BUDGET_ID and target_task_id == RELEASE_TASK_0128_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0126_BUDGET_ID and target_task_id == RELEASE_TASK_0127_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0125_BUDGET_ID and target_task_id == RELEASE_TASK_0126_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0124_BUDGET_ID and target_task_id == RELEASE_TASK_0125_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0123_BUDGET_ID and target_task_id == RELEASE_TASK_0124_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0122_BUDGET_ID and target_task_id == RELEASE_TASK_0123_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0121_BUDGET_ID and target_task_id == RELEASE_TASK_0122_BUDGET_ID) or previous_task_id == target_task_id or (previous_task_id == RELEASE_TASK_0120_BUDGET_ID and target_task_id == RELEASE_TASK_0121_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0119_BUDGET_ID and target_task_id == RELEASE_TASK_0120_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0118_BUDGET_ID and target_task_id == RELEASE_TASK_0119_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0117_BUDGET_ID and target_task_id == RELEASE_TASK_0118_BUDGET_ID) or (previous_task_id == RELEASE_TASK_0116_BUDGET_ID and target_task_id == RELEASE_TASK_0117_BUDGET_ID) or (previous_task_id == DEV_RESOURCES_TASK_ID and target_task_id == RELEASE_TASK_0116_BUDGET_ID) or (previous_task_id == RELEASE_TASK_015_BUDGET_ID and target_task_id == DEV_RESOURCES_TASK_ID) or (
        previous_task_id == RELEASE_TASK_012_BUDGET_ID
        and target_task_id == RELEASE_TASK_013_BUDGET_ID
    ) or (
        previous_task_id == RELEASE_TASK_013_BUDGET_ID
        and target_task_id == RELEASE_TASK_014_BUDGET_ID
    ) or (
        previous_task_id == RELEASE_TASK_014_BUDGET_ID
        and target_task_id == RELEASE_TASK_015_BUDGET_ID
    )


def _epoch_transition_versions_valid(
    previous_task_id: str, target_task_id: str, previous_sha: str, target_sha: str
) -> bool:
    """Bind an epoch transition to each endpoint's independently authorized release version."""

    if not _epoch_transition_tasks_compatible(previous_task_id, target_task_id):
        return False
    try:
        previous_version = _release_budget_spec(previous_task_id)[1]
        target_version = _release_budget_spec(target_task_id)[1]
    except ValueError:
        return False
    return (
        _git_version_at(previous_sha) == previous_version
        and _git_version_at(target_sha) == target_version
    )


def _release_task_budget_limit(task_id: str) -> int:
    if task_id == RELEASE_TASK_0126_BUDGET_ID:
        return RELEASE_TASK_0126_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0127_BUDGET_ID:
        return RELEASE_TASK_0127_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0128_BUDGET_ID:
        return RELEASE_TASK_0128_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0129_BUDGET_ID:
        return RELEASE_TASK_0129_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0130_BUDGET_ID:
        return RELEASE_TASK_0130_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0131_BUDGET_ID:
        return RELEASE_TASK_0131_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0132_BUDGET_ID:
        return RELEASE_TASK_0132_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0133_BUDGET_ID:
        return RELEASE_TASK_0133_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0134_BUDGET_ID:
        return RELEASE_TASK_0134_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0135_BUDGET_ID:
        return RELEASE_TASK_0135_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0136_BUDGET_ID:
        return RELEASE_TASK_0136_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0137_BUDGET_ID:
        return RELEASE_TASK_0137_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0138_BUDGET_ID:
        return RELEASE_TASK_0138_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0139_BUDGET_ID:
        return RELEASE_TASK_0139_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0140_BUDGET_ID:
        return RELEASE_TASK_0140_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0141_BUDGET_ID:
        return RELEASE_TASK_0141_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0142_BUDGET_ID:
        return RELEASE_TASK_0142_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0143_BUDGET_ID:
        return RELEASE_TASK_0143_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0144_BUDGET_ID:
        return RELEASE_TASK_0144_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0145_BUDGET_ID:
        return RELEASE_TASK_0145_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0146_BUDGET_ID:
        return RELEASE_TASK_0146_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0147_BUDGET_ID:
        return RELEASE_TASK_0147_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0148_BUDGET_ID:
        return RELEASE_TASK_0148_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0149_BUDGET_ID:
        return RELEASE_TASK_0149_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0150_BUDGET_ID:
        return RELEASE_TASK_0150_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0151_BUDGET_ID:
        return RELEASE_TASK_0151_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0125_BUDGET_ID:
        return RELEASE_TASK_0125_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0124_BUDGET_ID:
        return RELEASE_TASK_0124_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0123_BUDGET_ID:
        return RELEASE_TASK_0123_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0122_BUDGET_ID:
        return RELEASE_TASK_0122_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0121_BUDGET_ID:
        return RELEASE_TASK_0121_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0120_BUDGET_ID:
        return RELEASE_TASK_0120_BUDGET_LIMIT_BYTES
    if task_id == DEV_RESOURCES_TASK_ID:
        return DEV_RESOURCES_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_012_BUDGET_ID:
        return RELEASE_TASK_012_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_013_BUDGET_ID:
        return RELEASE_TASK_013_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_014_BUDGET_ID:
        return RELEASE_TASK_014_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0119_BUDGET_ID:
        return RELEASE_TASK_0119_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0118_BUDGET_ID:
        return RELEASE_TASK_0118_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0117_BUDGET_ID:
        return RELEASE_TASK_0117_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_0116_BUDGET_ID:
        return RELEASE_TASK_0116_BUDGET_LIMIT_BYTES
    if task_id == RELEASE_TASK_015_BUDGET_ID:
        return RELEASE_TASK_015_BUDGET_LIMIT_BYTES
    return RELEASE_TASK_BUDGET_LIMIT_BYTES


def _release_budget_record_is_valid(
    release_budget: dict,
    task_id: str,
    current_approval: str,
) -> bool:
    if (
        release_budget.get("limit_bytes") == _release_task_budget_limit(task_id)
        and release_budget.get("owner_approval") == current_approval
    ):
        return True
    return (
        task_id == RELEASE_TASK_0124_BUDGET_ID
        and release_budget.get("limit_bytes") == RELEASE_TASK_0124_PREVIOUS_BUDGET_LIMIT_BYTES
        and release_budget.get("owner_approval") == RELEASE_TASK_0124_PREVIOUS_BUDGET_APPROVAL
    ) or (
        task_id == RELEASE_TASK_0118_BUDGET_ID
        and release_budget.get("limit_bytes") == RELEASE_TASK_0118_PREVIOUS_BUDGET_LIMIT_BYTES
        and release_budget.get("owner_approval") == RELEASE_TASK_0118_PREVIOUS_BUDGET_APPROVAL
    ) or (
        task_id == RELEASE_TASK_0117_BUDGET_ID
        and release_budget.get("limit_bytes") == BUDGET_POLICY["closed_temporary_setup_bytes"]
        and release_budget.get("owner_approval") == RELEASE_TASK_0117_CLOSED_SETUP_APPROVAL
    ) or (
        task_id == RELEASE_TASK_0117_BUDGET_ID
        and release_budget.get("limit_bytes") == RELEASE_TASK_0117_PREVIOUS_BUDGET_LIMIT_BYTES
        and release_budget.get("owner_approval") == RELEASE_TASK_0117_PREVIOUS_BUDGET_APPROVAL
    ) or (
        task_id == DEV_RESOURCES_TASK_ID
        and release_budget.get("limit_bytes") == DEV_RESOURCES_PREVIOUS_BUDGET_LIMIT_BYTES
        and release_budget.get("owner_approval") == DEV_RESOURCES_BUDGET_APPROVAL
    ) or (
        task_id == RELEASE_TASK_012_BUDGET_ID
        and release_budget.get("limit_bytes") == RELEASE_TASK_012_INITIAL_BUDGET_LIMIT_BYTES
        and release_budget.get("owner_approval") == RELEASE_TASK_012_INITIAL_BUDGET_APPROVAL
    ) or (
        task_id == RELEASE_TASK_013_BUDGET_ID
        and release_budget.get("limit_bytes") == RELEASE_TASK_013_INITIAL_BUDGET_LIMIT_BYTES
        and release_budget.get("owner_approval") == RELEASE_TASK_013_INITIAL_BUDGET_APPROVAL
    ) or (
        task_id == RELEASE_TASK_013_BUDGET_ID
        and release_budget.get("limit_bytes") == RELEASE_TASK_013_PREVIOUS_BUDGET_LIMIT_BYTES
        and release_budget.get("owner_approval") == RELEASE_TASK_013_PREVIOUS_BUDGET_APPROVAL
    ) or (
        task_id == RELEASE_TASK_014_BUDGET_ID
        and release_budget.get("limit_bytes") == RELEASE_TASK_014_PREVIOUS_BUDGET_LIMIT_BYTES
        and release_budget.get("owner_approval") == RELEASE_TASK_014_PREVIOUS_BUDGET_APPROVAL
    ) or (
        task_id == RELEASE_TASK_015_BUDGET_ID
        and release_budget.get("limit_bytes") == RELEASE_TASK_015_BUDGET_LIMIT_BYTES
        and release_budget.get("owner_approval") == RELEASE_TASK_015_PREVIOUS_BUDGET_APPROVAL
    )

RELEASE_TASK_EPOCH_TRANSITION_APPROVAL = RELEASE_TASK_BUDGET_APPROVAL
RELEASE_TASK_EPOCH_REBASELINE_APPROVAL_ID = "call_4a31e293dabe487a98c54c4cdf706a07"
RELEASE_TASK_EPOCH_REBASELINE_APPROVAL = (
    "Owner 2026-10-15 approved one no-delete 0.1.5 evidence rebaseline while preserving the complete existing epoch history; "
    "the ordinary eight-hop transition limit remains unchanged."
)
# Separate single-use authority for release 0.1.13.  The Owner reply authorizes
# 0.1.13 epoch metadata only; the ordinary eight-hop chain was exhausted, so the
# coordinator records it through this no-delete rebaseline route.
RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL_ID = "call_6331409a3fcc4443b4b66fb4552c4254"
RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL = (
    "Owner 2026-10-25 replied 'Cho phép cập nhật metadata epoch 0.1.13' to question "
    "call_6331409a3fcc4443b4b66fb4552c4254, which scoped the change to 0.1.13 epoch metadata "
    "with no file deletion and no validator or protection relaxation. The ordinary eight-hop "
    "transition chain was exhausted, so the coordinator records this authority as one no-delete "
    "0.1.13 evidence rebaseline preserving the complete existing epoch history; the ordinary "
    "eight-hop transition limit remains unchanged."
)
# Second, independent single-use authority for release 0.1.13.  After the first
# rebaseline another ordinary eight-hop chain was exhausted; the Owner answered a new
# question with an exact phrase.  It does not reuse or reset the earlier approval.
RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL_ID_2 = "call_29c7ca59cc1947f89b14f31a4c7d289e"
RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL_2 = (
    "Owner 2026-10-26 answered question call_29c7ca59cc1947f89b14f31a4c7d289e "
    "(request_user_input_async) with the exact reply 'Cho phép thêm một lần rebaseline 0.1.13', "
    "authorizing one additional no-delete 0.1.13 epoch metadata rebaseline that preserves the complete "
    "existing epoch history and relaxes no validator or protection. It is distinct from the consumed "
    "call_6331409a3fcc4443b4b66fb4552c4254; the ordinary eight-hop transition limit remains unchanged."
)
# Third, independent single-use authority for release 0.1.13 (after the second ordinary eight-hop chain
# ended at epoch-20261026T080000Z-a445928).  Same exact Owner phrase, a fresh question, never a reuse.
RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL_ID_3 = "call_5c6b05faa7a54881a1c491eebbebc8a6"
RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL_3 = (
    "Owner 2026-10-26 answered question call_5c6b05faa7a54881a1c491eebbebc8a6 "
    "(request_user_input_async) with the exact reply 'Cho phép thêm một lần rebaseline 0.1.13', "
    "authorizing one further no-delete 0.1.13 epoch metadata rebaseline after the ordinary eight-hop chain "
    "ended at epoch-20261026T080000Z-a445928; it preserves the complete existing epoch history and relaxes no "
    "validator or protection. It is distinct from the consumed call_6331409a3fcc4443b4b66fb4552c4254 and "
    "call_29c7ca59cc1947f89b14f31a4c7d289e; the ordinary eight-hop transition limit remains unchanged."
)
# Fourth, independent single-use authority for release 0.1.13 (after the third ordinary eight-hop chain, which began at the
# third rebaseline epoch-20261026T090000Z-c065344, ended at epoch-20261026T170000Z-835f940).  The Owner answered question
# call_5fc7951df0eb4d5b845dd932e2818b7d with the exact phrase; the duplicate question call_7a14d22334674db79a585c81d2293c81
# was answered identically and refers to the SAME requested action, so it is ONE grant, never two.  Never a reuse.
RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL_ID_4 = "call_5fc7951df0eb4d5b845dd932e2818b7d"
RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL_4 = (
    "Owner 2026-10-26 answered question call_5fc7951df0eb4d5b845dd932e2818b7d "
    "(request_user_input_async) with the exact reply 'Cho phép thêm một lần rebaseline 0.1.13' "
    "(the duplicate question call_7a14d22334674db79a585c81d2293c81 was answered identically and refers to the same "
    "requested action: one grant), authorizing one further no-delete 0.1.13 epoch metadata rebaseline after the ordinary "
    "eight-hop chain ended at epoch-20261026T170000Z-835f940; it preserves the complete existing epoch history and "
    "relaxes no validator or protection. It is distinct from the consumed call_6331409a3fcc4443b4b66fb4552c4254, "
    "call_29c7ca59cc1947f89b14f31a4c7d289e and call_5c6b05faa7a54881a1c491eebbebc8a6; the ordinary eight-hop "
    "transition limit remains unchanged."
)
# Fifth, independent single-use authority for release 0.1.13 (after the fourth ordinary eight-hop chain, which began at the
# fourth rebaseline and ended at epoch-20261027T050000Z-5150fd9).  The Owner answered a fresh question call_567ecb4e733c463c8cd2b1fe2bb51ef6
# with the exact phrase below.  Never a reuse of an earlier approval.
RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL_ID_5 = "call_567ecb4e733c463c8cd2b1fe2bb51ef6"
RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL_5 = (
    "Owner 2026-10-27 answered question call_567ecb4e733c463c8cd2b1fe2bb51ef6 "
    "(request_user_input_async) with the exact reply 'Cho phép một lần rebaseline', authorizing ONE additional "
    "no-delete 0.1.13 epoch metadata rebaseline after the ordinary eight-hop chain ended at "
    "epoch-20261027T050000Z-5150fd9, so that the native checks can run at the docs-only HEAD that follows candidate "
    "source 5150fd97d159c15456eac704f2aff337cbfd5f22; it preserves the complete existing epoch history, deletes "
    "nothing and relaxes no validator or protection. It is distinct from the consumed "
    "call_6331409a3fcc4443b4b66fb4552c4254, call_29c7ca59cc1947f89b14f31a4c7d289e, "
    "call_5c6b05faa7a54881a1c491eebbebc8a6 and call_5fc7951df0eb4d5b845dd932e2818b7d; the ordinary eight-hop "
    "transition limit remains unchanged."
)
# Sixth, independent single-use authority for release 0.1.13 (after the fifth ordinary eight-hop chain, which began at the
# fifth rebaseline epoch-20261027T120000Z-494a1c9 and ended at epoch-20261028T020000Z-05b1e04).  There is no question call id this
# time: the Owner's DIRECT reply (2026-10-28, quoted exactly below) granted full authority to finish the release, and the
# coordinator records it as this single-use authority.  Never a reuse of an earlier approval.
RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL_ID_6 = "owner-direct-20261028-lam-cho-xong"
RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL_6 = (
    "Owner 2026-10-28 answered directly with the exact words 'Làm cho xong đi, t cho m toàn quyền', which resolves the pending "
    "authority questions for release 0.1.13 and authorizes ONE additional no-delete 0.1.13 epoch metadata rebaseline after the "
    "ordinary eight-hop chain ended at epoch-20261028T020000Z-05b1e04, so that the focused and affected gates for the bounded trace-abort "
    "performance correction and a new candidate can run at the next source commit; the packaged candidate p13o stays bound to source "
    "4809077aecf614edbe26d30ebb0c7238bb3348c0. It preserves the complete existing epoch history, deletes nothing and relaxes no validator or "
    "protection. It is distinct from the consumed call_6331409a3fcc4443b4b66fb4552c4254, call_29c7ca59cc1947f89b14f31a4c7d289e, "
    "call_5c6b05faa7a54881a1c491eebbebc8a6, call_5fc7951df0eb4d5b845dd932e2818b7d and call_567ecb4e733c463c8cd2b1fe2bb51ef6; the ordinary "
    "eight-hop transition limit remains unchanged."
)
# First, independent single-use authority for release 0.1.14 (the ordinary eight-hop chain from epoch-20261028T070000Z-e6b2efa ended at
# epoch-20261029T040000Z-3b014fd).  The Owner's DIRECT reply (2026-10-29, quoted exactly below) is recorded as this single-use authority;
# it is never a reuse of an earlier 0.1.13 approval.
RELEASE_TASK_014_EPOCH_REBASELINE_APPROVAL_ID = "owner-direct-20261029-cho-phep-lam-di-014"
RELEASE_TASK_014_EPOCH_REBASELINE_APPROVAL = (
    "Owner 2026-10-29 answered directly with the exact words 'cho phép, làm đi để t test' (after Brain explained the eight-hop limit and asked for "
    "a rebaseline for the exact 0.1.14 fix campaign) and authorizes ONE no-delete 0.1.14 epoch metadata rebaseline after the ordinary eight-hop "
    "chain ended at epoch-20261029T040000Z-3b014fd, so that the focused gates and one DEV build for the seven bounded style fixes at source "
    "7caef0d407b2996938071bb2bb76a4d4c463b090 (and its authority/focused-prerequisite descendants) can run; the version stays 0.1.14 and the public "
    "v0.1.14 release at source 002035a4a523fb09a538dc0f20879c6cffc186c9 is unchanged (no push, release or tag replacement). It preserves the complete "
    "existing epoch history, deletes nothing and relaxes no validator or protection. It is distinct from every 0.1.13 approval "
    "(owner-direct-20261028-lam-cho-xong and the earlier question ids); the ordinary eight-hop transition limit remains unchanged."
)
# Owner reply to the pending question; independent single-use authority, no guard change.
RELEASE_TASK_014_EPOCH_REBASELINE_APPROVAL_ID_2 = "call_58ba2f8e4ba1469da8255b76b2617e83"
RELEASE_TASK_014_EPOCH_REBASELINE_APPROVAL_2 = (
    "Owner 2026-10-30 answered question call_58ba2f8e4ba1469da8255b76b2617e83 with the exact reply "
    "'Cho phép một lần rebaseline 0.1.14', authorizing ONE additional no-delete epoch metadata rebaseline "
    "for the bounded Patch badge and OCR localization fixes after source 3ebe495bc1ad927edbdb24dd2a4677694c876f87, "
    "including the prepared idle-badge/worker-phrase patch, authority and focused prerequisite descendants, "
    "standard focused gates and one DEV candidate build. Version stays 0.1.14; no push, release or tag change. "
    "All prior approvals remain consumed, full chain history/CAS/inventory/rollback/no-writer guards stay, "
    "no files are deleted and no validator or protection is relaxed; the ordinary eight-hop limit is unchanged."
)
# Third, independent single-use authority for release 0.1.14 (the second chain ended at epoch-20261031-fixed10-014-9248f97 after the eighth
# ordinary hop).  The Owner's DIRECT reply is recorded verbatim; it never reuses an earlier 0.1.13 or 0.1.14 approval.
RELEASE_TASK_014_EPOCH_REBASELINE_APPROVAL_ID_3 = "owner-direct-20261031-cho-phep-reset-metadata-fixed11-014"
RELEASE_TASK_014_EPOCH_REBASELINE_APPROVAL_3 = (
    "Owner 2026-10-31 answered directly 'cho phep' to the question 'reset metadata một lần để build app fixed11; không xóa dữ liệu, không nới guard, "
    "không release', authorizing ONE additional no-delete release-0.1.14 epoch metadata rebaseline, bounded to the four fixed10 native-QA findings R1-R4 "
    "(source 8cdeeecae1db837ea5f71ba39e653ea18493b9b8 and its authority/focused-prerequisite descendants), the standard focused gate and ONE local "
    "DEV candidate build (style-fixed11-0.1.14). Version stays 0.1.14; no push, release, tag or updater change. All prior approvals remain consumed, "
    "full chain history/CAS/inventory/rollback/clean-source/no-writer guards stay, no files are deleted, no validator or protection is relaxed, "
    "and the ordinary eight-hop limit and the approval-history depth bound are unchanged."
)
# authorization_id -> (release task, release version, exact authority statement)
EPOCH_REBASELINE_AUTHORIZATIONS = {
    RELEASE_TASK_0150_REBASELINE_ID: (RELEASE_TASK_0150_BUDGET_ID, "0.1.50", RELEASE_TASK_0150_REBASELINE_APPROVAL),
    RELEASE_TASK_0141_REBASELINE_ID: (RELEASE_TASK_0141_BUDGET_ID, "0.1.41", RELEASE_TASK_0141_REBASELINE_APPROVAL),
    RELEASE_TASK_0133_REBASELINE_ID: (RELEASE_TASK_0133_BUDGET_ID, "0.1.33", RELEASE_TASK_0133_REBASELINE_APPROVAL),
    RELEASE_TASK_0127_REBASELINE_ID: (RELEASE_TASK_0127_BUDGET_ID, "0.1.27", RELEASE_TASK_0127_REBASELINE_APPROVAL),
    RELEASE_TASK_0124_REBASELINE_ID: (RELEASE_TASK_0124_BUDGET_ID, "0.1.24", RELEASE_TASK_0124_REBASELINE_APPROVAL),
    RELEASE_TASK_0121_REBASELINE_ID: (RELEASE_TASK_0121_BUDGET_ID, "0.1.21", RELEASE_TASK_0121_REBASELINE_APPROVAL),
    RELEASE_TASK_0119_REBASELINE_ID: (RELEASE_TASK_0119_BUDGET_ID, "0.1.19", RELEASE_TASK_0119_REBASELINE_APPROVAL),
    RELEASE_TASK_0117_REBASELINE_ID_2: (RELEASE_TASK_0117_BUDGET_ID, "0.1.17", RELEASE_TASK_0117_REBASELINE_APPROVAL_2),
    RELEASE_TASK_0117_REBASELINE_ID: (RELEASE_TASK_0117_BUDGET_ID, "0.1.17", RELEASE_TASK_0117_REBASELINE_APPROVAL),
    RELEASE_TASK_0116_REBASELINE_ID_2: (RELEASE_TASK_0116_BUDGET_ID, "0.1.16", RELEASE_TASK_0116_REBASELINE_APPROVAL_2),
    RELEASE_TASK_0116_REBASELINE_ID: (RELEASE_TASK_0116_BUDGET_ID, "0.1.16", RELEASE_TASK_0116_REBASELINE_APPROVAL),
    DEV_RESOURCES_REBASELINE_ID_2: (DEV_RESOURCES_TASK_ID, "0.1.15", DEV_RESOURCES_REBASELINE_APPROVAL_2),
    DEV_RESOURCES_REBASELINE_ID: (DEV_RESOURCES_TASK_ID, "0.1.15", DEV_RESOURCES_BUDGET_APPROVAL),
    RELEASE_TASK_014_EPOCH_REBASELINE_APPROVAL_ID_3: (RELEASE_TASK_014_BUDGET_ID, "0.1.14", RELEASE_TASK_014_EPOCH_REBASELINE_APPROVAL_3),
    RELEASE_TASK_014_EPOCH_REBASELINE_APPROVAL_ID_2: (RELEASE_TASK_014_BUDGET_ID, "0.1.14", RELEASE_TASK_014_EPOCH_REBASELINE_APPROVAL_2),
    RELEASE_TASK_EPOCH_REBASELINE_APPROVAL_ID: (
        RELEASE_TASK_BUDGET_ID, "0.1.5", RELEASE_TASK_EPOCH_REBASELINE_APPROVAL
    ),
    RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL_ID: (
        RELEASE_TASK_013_BUDGET_ID, "0.1.13", RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL
    ),
    RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL_ID_2: (
        RELEASE_TASK_013_BUDGET_ID, "0.1.13", RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL_2
    ),
    RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL_ID_3: (
        RELEASE_TASK_013_BUDGET_ID, "0.1.13", RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL_3
    ),
    RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL_ID_4: (
        RELEASE_TASK_013_BUDGET_ID, "0.1.13", RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL_4
    ),
    RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL_ID_5: (
        RELEASE_TASK_013_BUDGET_ID, "0.1.13", RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL_5
    ),
    RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL_ID_6: (
        RELEASE_TASK_013_BUDGET_ID, "0.1.13", RELEASE_TASK_013_EPOCH_REBASELINE_APPROVAL_6
    ),
    RELEASE_TASK_014_EPOCH_REBASELINE_APPROVAL_ID: (
        RELEASE_TASK_014_BUDGET_ID, "0.1.14", RELEASE_TASK_014_EPOCH_REBASELINE_APPROVAL
    ),
}
PROJECT_SIZE_EXEMPTIONS = {
    ".dev-env": "shared DEV Python/SDK/NuGet/model cache (11 GiB cap; Owner 2026-10-19 R&D approval, raised from 6 GiB by Owner call_4a1f654ae2e3411daf215456e67807d7 2026-11-03 for the bounded Hy-MT2-7B test)",
}

# The registry's OS-held lock guard (tests/lib/work_paths.py): a persistent, always empty control file next to the manifest.
REGISTRY_LOCK_GUARD_NAME = "artifacts_manifest.json.lock.guard"

# Keep relative to WORK_ROOT
KEEP_PATHS = {
    "game-copy",
    "mt_pipeline_copy",
    "artifacts_manifest.json",
    "evidence",
    "models",
    "release_verify",
}

# Entire directories under _work that are safe to remove when not locked
DELETE_DIR_NAMES = {
    "game_copy_vi",
    "release_e2e",
    "wpf_ui_screenshot",
    "mt_pipeline_endurance",
    "mt_pipeline_bench500",
    "mt_pipeline_bench_strat500",
    "vh_parity_bench500",
    "worker_translate",
    "worker_tasks",
    "qa_m3",
    "mt_endurance_5fix",
    "artifacts_hard_probe",
    "icon_probe",
    "smoke_m3",
    "smoke_patch_dbg",
    "tests",
    "crash_investigation",
    "addr_isolation",
    "phase3_flags_probe",
}

# Explicit migration paths retained for generic, reproducible test output.
# A future similarly-named directory is not automatically disposable.
EXTRA_DELETE_PATHS = {
    "coverage/file_roundtrip",
}

EXTRA_DELETE_GLOBS = {
    "unity_patch/previous_patch_out_*",
}


# Cleanup is allowed to inspect a large, pre-existing _work tree, but it must
# never make the caller wait forever while trying to classify it.  These are
# safety limits, not completeness shortcuts: exhausting either limit makes
# the run REVIEW_REQUIRED and prevents deletion.
DEFAULT_INVENTORY_TIMEOUT_SECONDS = 30.0
DEFAULT_INVENTORY_MAX_ITEMS = 150_000
# Hashing every small file in a retained Python/runtime tree can turn a
# bounded inventory into a multi-gigabyte read.  Size/mtime remain the primary
# modification signature; exact hashes are retained for genuinely small
# files, which is sufficient for duplicate measurement and focused tests.
DEFAULT_HASH_MAX_BYTES = 64 * 1024
DEFAULT_HASH_BUDGET_BYTES = 32 * 1024 * 1024

PROSPECTIVE_EPOCH_SCHEMA_VERSION = 1
PROSPECTIVE_EPOCH_POLICY_VERSION = "prospective-artifact-registry-v1"
INCIDENT_SCOPE_ID = "registry-incident-20260921-f1be76ac406840afb654f151df148bc8"
INCIDENT_REGISTRY_SHA256 = "2091DC0FFCBCC0FE30F748CF63A0D6F7CFC0CAE3129A241331C6B0DC81251EDB"
INCIDENT_REGISTRY_COUNT = 6
HISTORICAL_REGISTRY_SHA256 = "26FD19AB082EEA28ED0F8DA0BEF63EB4521F8FC05FB01B4FE24EE41AE7D3B948"
HISTORICAL_REGISTRY_COUNT = 19030


class InventoryFailure(RuntimeError):
    """A bounded inventory could not establish a complete classification."""

    def __init__(self, details: dict):
        self.details = dict(details)
        super().__init__(str(self.details.get("reason") or "inventory failed"))


@dataclass
class InventoryBudget:
    """Shared wall-clock/item budget for one cleanup operation."""

    timeout_seconds: float = DEFAULT_INVENTORY_TIMEOUT_SECONDS
    max_items: int = DEFAULT_INVENTORY_MAX_ITEMS
    max_hash_bytes: int = DEFAULT_HASH_BUDGET_BYTES
    started: float = field(default_factory=time.monotonic)
    items_seen: int = 0
    hashed_bytes: int = 0
    failure: dict | None = None

    def __post_init__(self) -> None:
        try:
            self.timeout_seconds = float(self.timeout_seconds)
        except (TypeError, ValueError):
            self.timeout_seconds = DEFAULT_INVENTORY_TIMEOUT_SECONDS
        if not math.isfinite(self.timeout_seconds):
            self.timeout_seconds = DEFAULT_INVENTORY_TIMEOUT_SECONDS
        try:
            self.max_items = int(self.max_items)
        except (TypeError, ValueError):
            self.max_items = DEFAULT_INVENTORY_MAX_ITEMS
        self.max_items = max(1, self.max_items)
        try:
            self.max_hash_bytes = int(self.max_hash_bytes)
        except (TypeError, ValueError):
            self.max_hash_bytes = DEFAULT_HASH_BUDGET_BYTES
        self.max_hash_bytes = max(0, self.max_hash_bytes)

    def reserve_hash(self, size: int) -> bool:
        """Bound optional duplicate-measurement I/O without failing inventory."""

        amount = max(0, int(size))
        if self.hashed_bytes + amount > self.max_hash_bytes:
            return False
        self.hashed_bytes += amount
        return True

    def check_deadline(self, path: Path, *, phase: str = "inventory") -> None:
        """Check the shared wall-clock deadline without consuming an item slot."""

        if self.failure:
            raise InventoryFailure(self.failure)
        if self.timeout_seconds <= 0 or time.monotonic() - self.started >= self.timeout_seconds:
            reason = "inventory_timeout" if phase == "inventory" else "cleanup_timeout"
            self.failure = {
                "status": "TIMEOUT",
                "reason": reason,
                "phase": phase,
                "path": str(path),
                "items_seen": self.items_seen,
                "timeout_seconds": self.timeout_seconds,
                "max_items": self.max_items,
            }
            raise InventoryFailure(self.failure)

    def check(self, path: Path) -> None:
        """Raise as soon as the bounded operation can no longer be trusted."""

        self.check_deadline(path, phase="inventory")
        if self.items_seen >= self.max_items:
            self.failure = {
                "status": "LIMIT",
                "reason": "inventory_item_limit",
                "path": str(path),
                "items_seen": self.items_seen,
                "timeout_seconds": self.timeout_seconds,
                "max_items": self.max_items,
            }
            raise InventoryFailure(self.failure)
        self.items_seen += 1

    def report(self) -> dict:
        failure = dict(self.failure or {})
        return {
            "complete": self.failure is None,
            "status": str(failure.get("status") or "PASS"),
            "reason": failure.get("reason"),
            "path": failure.get("path"),
            "items_seen": self.items_seen,
            "timeout_seconds": self.timeout_seconds,
            "max_items": self.max_items,
            "hashed_bytes": self.hashed_bytes,
            "hash_budget_bytes": self.max_hash_bytes,
            "failure": failure or None,
        }


def _new_inventory_budget(
    budget: InventoryBudget | None = None,
    *,
    timeout_seconds: float | None = None,
    max_items: int | None = None,
) -> InventoryBudget:
    if budget is not None:
        return budget
    return InventoryBudget(
        timeout_seconds=(
            DEFAULT_INVENTORY_TIMEOUT_SECONDS
            if timeout_seconds is None
            else timeout_seconds
        ),
        max_items=(DEFAULT_INVENTORY_MAX_ITEMS if max_items is None else max_items),
    )


def _inventory_error(path: Path, exc: BaseException) -> dict:
    if isinstance(exc, InventoryFailure):
        return dict(exc.details)
    return {
        "status": "ERROR",
        "reason": "inventory_error",
        "path": str(path),
        "error": str(exc),
    }


def _filesystem_path(path: Path, *, force: bool = False) -> Path:
    """Windows long-path spelling for IO only; policy keeps canonical paths."""
    text = os.fspath(path)
    if os.name != "nt" or text.startswith("\\\\?\\") or (not force and len(text) < 240):
        return path
    if text.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + text[2:])
    return Path("\\\\?\\" + os.path.abspath(text))


def _bounded_dir_size(
    path: Path,
    budget: InventoryBudget,
    *,
    include_protected: bool = False,
    skip_retained: bool = False,
) -> int:
    """Return size without following protected trees or leaving the budget."""

    path = _absolute_path(Path(path).expanduser())
    if not path.exists():
        return 0
    if not include_protected and (
        is_protected_path(path) or (skip_retained and _is_explicit_keep(path))
    ):
        return 0
    total = 0
    pending = [path]
    while pending:
        current = pending.pop()
        budget.check(current)
        try:
            if current.is_symlink():
                continue
            if _filesystem_path(current).is_file():
                total += int(_filesystem_path(current).stat().st_size)
                continue
            with os.scandir(_filesystem_path(current)) as entries:
                for entry in entries:
                    child = current / entry.name
                    budget.check(child)
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        resolved = _absolute_path(child)
                        if not include_protected and (
                            is_protected_path(resolved)
                            or (skip_retained and _is_explicit_keep(resolved))
                        ):
                            continue
                        pending.append(child)
                    else:
                        total += int(entry.stat(follow_symlinks=False).st_size)
        except OSError as exc:
            raise InventoryFailure(_inventory_error(current, exc)) from exc
    return total


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def human_gb(n: int) -> float:
    return round(n / (1024**3), 3)


def size_tree(
    path: Path,
    depth: int = 1,
    *,
    budget: InventoryBudget | None = None,
    include_protected: bool = False,
    skip_retained: bool = False,
) -> dict:
    budget = _new_inventory_budget(budget)
    path = _absolute_path(Path(path).expanduser())
    out: dict = {
        "path": str(path),
        "bytes": 0,
        "gb": 0.0,
        "children": [],
        "complete": True,
        "inventory": budget.report(),
    }
    if not path.exists():
        return out
    try:
        total = _bounded_dir_size(
            path,
            budget,
            include_protected=include_protected,
            skip_retained=skip_retained,
        )
    except InventoryFailure as exc:
        out["complete"] = False
        out["error"] = _inventory_error(path, exc)
        out["inventory"] = budget.report()
        return out
    out["bytes"] = total
    out["gb"] = human_gb(total)
    if depth <= 0 or path.is_file() or is_protected_path(path) and not include_protected:
        out["inventory"] = budget.report()
        return out
    kids = []
    try:
        with os.scandir(_filesystem_path(path)) as entries:
            for entry in entries:
                child = path / entry.name
                try:
                    budget.check(child)
                    if entry.is_symlink():
                        continue
                    protected = entry.is_dir(follow_symlinks=False) and is_protected_path(child)
                    retained = entry.is_dir(follow_symlinks=False) and _is_explicit_keep(child)
                    if (protected or (skip_retained and retained)) and not include_protected:
                        kids.append(
                            {
                                "name": child.name,
                                "bytes": 0,
                                "gb": 0.0,
                                "is_dir": True,
                                "protected": True,
                                "complete": True,
                            }
                        )
                        continue
                    b = _bounded_dir_size(
                        child,
                        budget,
                        include_protected=include_protected,
                        skip_retained=skip_retained,
                    )
                    kids.append(
                        {
                            "name": child.name,
                            "bytes": b,
                            "gb": human_gb(b),
                            "is_dir": entry.is_dir(follow_symlinks=False),
                            "complete": True,
                        }
                    )
                except (InventoryFailure, OSError) as exc:
                    out["complete"] = False
                    out.setdefault("errors", []).append(_inventory_error(child, exc))
                    if isinstance(exc, InventoryFailure):
                        break
    except OSError as exc:
        out["complete"] = False
        out.setdefault("errors", []).append(_inventory_error(path, exc))
    if out["complete"]:
        kids.sort(key=lambda x: x["bytes"], reverse=True)
        out["children"] = kids[:40]
    else:
        out["children"] = kids[:40]
    out["inventory"] = budget.report()
    return out


def write_size_report(
    dest: Path | None = None,
    *,
    timeout_seconds: float | None = None,
    max_items: int | None = None,
) -> dict:
    dest = dest or SIZE_REPORT
    ensure_work_root()
    budget = _new_inventory_budget(
        timeout_seconds=timeout_seconds,
        max_items=max_items,
    )
    report = {
        "utc": utc_now(),
        "dev_root": str(ROOT),
        "work_root": str(WORK_ROOT),
        "dev_total": size_tree(ROOT, depth=0, budget=budget),
        "work": size_tree(WORK_ROOT, depth=1, budget=budget),
        "evidence": size_tree(WORK_ROOT / "evidence", depth=1, budget=budget),
    }
    # fill totals
    report["dev_total_gb"] = report["dev_total"]["gb"] if report["dev_total"]["complete"] else None
    report["work_total_gb"] = report["work"]["gb"] if report["work"]["complete"] else None
    report["inventory"] = budget.report()
    dest.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def _rel_under_work(path: Path) -> str:
    resolved = path.resolve()
    default_root = WORK_ROOT.resolve()
    if resolved == default_root or default_root in resolved.parents:
        root = default_root
    else:
        configured = str(os.environ.get("VNTEXT_ARTIFACT_SCOPE_ROOT") or "").strip()
        root = Path(configured).expanduser().resolve() if configured else default_root
    return str(resolved.relative_to(root)).replace("\\", "/")


def is_keep(path: Path, *, allow_registered_disposable: bool = False) -> bool:
    if is_protected_path(path):
        return True
    if not path_under_work(path):
        return True  # never delete outside _work from this tool
    rel = _rel_under_work(path)
    if rel in KEEP_PATHS and not allow_registered_disposable:
        return True
    for keep in KEEP_PATHS:
        if not allow_registered_disposable and (rel == keep or rel.startswith(keep.rstrip("/") + "/")):
            return True
    # always keep mt_pipeline_copy backups folder (csv.bak)
    if rel.startswith("mt_pipeline_copy/"):
        return True
    if (not allow_registered_disposable) and (path == E2E_GAME_COPY or E2E_GAME_COPY.resolve() in path.resolve().parents or path.resolve() == E2E_GAME_COPY.resolve()):
        return True
    return False


def purge_terminal_test_run(*, before: dict | None, owner_test_pending: bool = False) -> dict:
    """Dispose a fresh terminal TEST_RUN, including registry/report files.

    A pre-existing tree is never mass-deleted.  Feature runs therefore either
    start from an empty TEST_RUN and end absent, or retain the tree explicitly
    for OWNER_TEST_PENDING review.
    """

    if owner_test_pending:
        return {"ok": True, "status": "OWNER_TEST_PENDING", "deleted": []}
    prior = (before or {}).get("items") or {}
    if prior:
        retained = _retained_epoch_metadata_terminal_state(before)
        if retained.get("ok"):
            return {
                "ok": True,
                "status": "RETAINED_EPOCH_METADATA",
                "deleted": [],
                "retained_paths": retained.get("retained_paths", []),
                "inventory_complete": True,
            }
        return {
            "ok": False,
            "status": "REVIEW_REQUIRED",
            "reason": "preexisting_test_run_content",
            "detail": retained.get("reason"),
            "deleted": [],
        }
    if not WORK_ROOT.exists():
        return {"ok": True, "status": "ABSENT", "deleted": []}
    deleted: list[dict] = []
    budget = InventoryBudget()
    for child in list(WORK_ROOT.iterdir()):
        safe_rmtree(
            child,
            deleted,
            reason="terminal TEST_RUN disposal",
            budget=budget,
            allow_registered_disposable=True,
            registered_entries=[],
        )
    if WORK_ROOT.exists():
        try:
            WORK_ROOT.rmdir()
        except OSError as exc:
            deleted.append({"path": str(WORK_ROOT), "skipped": True, "reason": f"rmdir:{exc}"})
    ok = not any(item.get("skipped") for item in deleted) and not WORK_ROOT.exists()
    return {"ok": ok, "status": "PASS" if ok else "REVIEW_REQUIRED", "deleted": deleted}


def _retained_epoch_metadata_terminal_state(before: dict | None) -> dict:
    """Allow an already-registered epoch ledger to survive a test wrapper."""

    prior_items = (before or {}).get("items") or {}
    if not (before or {}).get("complete", True) or not prior_items:
        return {"ok": False, "reason": "prior_inventory_incomplete_or_empty"}
    budget = InventoryBudget()
    current = snapshot_tree(WORK_ROOT, budget=budget, include_hashes=True, skip_retained=False)
    if not current.get("complete") or budget.failure:
        return {"ok": False, "reason": "terminal_inventory_incomplete"}
    prior_paths = set(prior_items)
    current_paths = set(current.get("items", {}))
    added_paths = current_paths - prior_paths
    if added_paths or prior_paths - current_paths:
        return {"ok": False, "reason": "terminal_paths_differ_from_prior_inventory"}
    manifest, _raw, manifest_errors = _strict_registry_snapshot()
    if manifest_errors or _epoch_manifest_shape(manifest):
        return {"ok": False, "reason": "terminal_registry_invalid"}
    reconciled = reconcile_registry(persist=False, budget=budget, inventory=current)
    if (
        not reconciled.get("inventory_complete")
        or reconciled.get("errors")
        or reconciled.get("metadata_issues")
        or reconciled.get("unknown")
        or reconciled.get("locked")
        or reconciled.get("unexpected_missing")
    ):
        return {
            "ok": False,
            "reason": "terminal_registry_reconciliation_incomplete",
            "inventory_complete": reconciled.get("inventory_complete"),
            "errors": reconciled.get("errors", [])[:10],
            "metadata_issues": reconciled.get("metadata_issues", [])[:10],
            "unknown": reconciled.get("unknown", [])[:10],
            "locked": reconciled.get("locked", [])[:10],
            "unexpected_missing": reconciled.get("unexpected_missing", [])[:10],
        }
    epoch = manifest.get("prospective_epoch")
    epoch_failures = _epoch_verify_files(epoch, manifest=manifest) if isinstance(epoch, dict) else ["active_epoch_missing"]
    if epoch_failures:
        return {"ok": False, "reason": "terminal_epoch_metadata_invalid", "details": epoch_failures}
    if _prospective_epoch_pending_reasons(manifest):
        return {"ok": False, "reason": "terminal_epoch_transaction_pending"}
    classified = _classify_prospective_inventory(current, reconciled)
    registry_by_path = {
        os.path.normcase(os.path.abspath(str(item.get("path") or ""))): item
        for item in reconciled.get("entries", [])
        if isinstance(item, dict) and item.get("path")
    }
    retained_paths = []
    for item in classified:
        relative = str(item.get("relative_path") or "").replace("\\", "/")
        if relative == REGISTRY_LOCK_GUARD_NAME and item.get("kind") == "file" and int(item.get("bytes") or 0) == 0:
            continue                                                    # empty registry lock guard: control file, never evidence
        if item.get("lifecycle") != "RETAINED":
            return {"ok": False, "reason": "terminal_content_not_registered_retained"}
        if relative not in prior_paths:
            return {"ok": False, "reason": "terminal_content_not_in_prior_inventory"}
        path = Path(str(item.get("path") or ""))
        entry = registry_by_path.get(os.path.normcase(os.path.abspath(os.fspath(path)))) or {}
        owner = str(entry.get("owner") or "")
        purpose = str(entry.get("purpose") or "")
        kind = str(item.get("kind") or "")
        allowed = (
            relative == "artifacts_manifest.json"
            or (
                relative.startswith("artifact-registry-epochs/")
                # Epochs created before the registry epoch owner existed are registered RETAINED by cleanup_work_artifacts.py itself; the
                # chain (policy, ledger, rollback, hashes, approval history) was verified above, so their owner is accepted read-only.
                and owner in {"artifact_registry_epoch", "cleanup_work_artifacts.py"}
                and kind in {"file", "directory"}
            )
            or (relative == "artifact-registry-epochs" and owner == "cleanup_work_artifacts.py")
            or (
                relative == "cleanup_post_test.jsonl"
                and owner == "cleanup_work_artifacts.py"
                and purpose == "append-only post-test cleanup history"
            )
            or (
                (relative == "tmp" or relative.startswith("tmp/"))
                and owner == "work_temp_dir"
                and (
                    purpose.startswith("retained container for temporary workspaces")
                    or (relative == "tmp" and purpose == "retained root for canonical temporary workspaces")
                )
                and kind == "directory"
            )
            or (
                relative.startswith("RELEASE_RUN/release_gate/")
                and owner == "release/run_regression.ps1"
                and (purpose == "Release regression evidence directory" or purpose.startswith("Release regression "))
            )
            or (
                re.fullmatch(r"canonical-run-[0-9a-f]{32}\.md", relative) is not None
                and owner == "run_with_cleanup.py"
                and purpose == "disposable canonical runner outcome and lifecycle evidence"
                and kind == "file"
                and int(item.get("bytes") or 0) <= 256 * 1024
            )
        )
        if not allowed:
            return {"ok": False, "reason": "terminal_retained_path_outside_evidence_allowlist", "path": relative}
        if relative == "tmp":
            if kind != "directory" or any(
                str(candidate.get("relative_path") or "").startswith("tmp/")
                and str(candidate.get("kind") or "") != "directory"
                for candidate in classified
            ):
                return {"ok": False, "reason": "terminal_temp_container_not_empty", "path": relative}
        elif relative.startswith("tmp/"):
            if kind != "directory" or any(
                str(candidate.get("relative_path") or "").startswith(relative.rstrip("/") + "/")
                for candidate in classified
            ):
                return {"ok": False, "reason": "terminal_temp_container_not_empty", "path": relative}
        previous = prior_items.get(relative)
        if (
            previous
            and kind == "file"
            and relative not in {"cleanup_post_test.jsonl", "artifacts_manifest.json"}
            and not relative.startswith("artifact-registry-epochs/")
        ):
            old_hash = str(previous.get("sha256") or "").lower()
            new_hash = str(item.get("sha256") or "").lower()
            if (
                not new_hash
                and re.fullmatch(r"canonical-run-[0-9a-f]{32}\.md", relative) is not None
                and owner == "run_with_cleanup.py"
                and purpose == "disposable canonical runner outcome and lifecycle evidence"
                and kind == "file"
                and int(item.get("bytes") or 0) <= 256 * 1024
            ):
                try:
                    new_hash = _sha256_file(path).lower()
                except OSError:
                    new_hash = ""
            if not old_hash or not new_hash or old_hash != new_hash:
                return {
                    "ok": False,
                    "reason": "terminal_retained_evidence_hash_changed",
                    "path": relative,
                    "before_sha256": old_hash,
                    "current_sha256": new_hash,
                }
        if relative == "cleanup_post_test.jsonl" and previous:
            old_content = Path(str(previous.get("path") or "")).read_bytes()
            new_content = path.read_bytes()
            if not new_content.startswith(old_content):
                return {"ok": False, "reason": "terminal_cleanup_history_not_append_only", "path": relative}
        retained_paths.append(relative)
    if not retained_paths:
        return {"ok": False, "reason": "terminal_retained_epoch_metadata_not_found"}
    return {"ok": True, "retained_paths": sorted(retained_paths)}


def safe_rmtree(
    path: Path,
    deleted: list[dict],
    *,
    reason: str,
    budget: InventoryBudget | None = None,
    allow_registered_disposable: bool = False,
    registered_entries: list[dict] | None = None,
) -> bool:
    # Do not resolve and then delete through a registered symlink/reparse
    # point. The project-size inventory also marks links incomplete.
    try:
        link_stat = path.lstat()
    except FileNotFoundError:
        return False
    except OSError as exc:
        deleted.append({"path": str(path), "skipped": True, "reason": f"stat_error:{exc}"})
        return False
    if stat.S_ISLNK(link_stat.st_mode) or getattr(link_stat, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
        deleted.append({"path": str(path), "skipped": True, "reason": "link_or_reparse_point"})
        return False
    if not path.exists():
        return False
    try:
        path = cleanup_target(path, "safe cleanup")
    except RuntimeError as exc:
        deleted.append({"path": str(path), "skipped": True, "reason": "protected_or_outside", "error": str(exc)})
        return False
    if is_keep(path, allow_registered_disposable=allow_registered_disposable):
        deleted.append({"path": str(path), "skipped": True, "reason": "keep_policy"})
        return False
    if allow_registered_disposable:
        if registered_entries is None:
            from work_paths import _load_manifest

            registered_entries = _load_manifest().get("artifacts", [])
        keeper = _registered_keep_blocker(path, registered_entries)
        if keeper is not None:
            deleted.append({
                "path": str(path),
                "skipped": True,
                "reason": "registered_non_disposable_descendant",
                "blocking_id": keeper.get("id"),
            })
            return False
    # Never kill a process as part of cleanup.  A live game process makes the
    # target LOCKED and the caller must fail closed or retry later.
    if path.is_dir() and processes_using(path):
        deleted.append({"path": str(path), "skipped": True, "reason": "locked_by_process"})
        return False
    budget = _new_inventory_budget(budget)
    try:
        nbytes = _bounded_dir_size(path, budget)
    except (InventoryFailure, OSError) as exc:
        deleted.append(
            {
                "path": str(path),
                "skipped": True,
                "reason": _inventory_error(path, exc)["reason"],
                "error": _inventory_error(path, exc),
            }
        )
        return False
    try:
        if path.is_file() or path.is_symlink():
            path.unlink(missing_ok=True)
        else:
            shutil.rmtree(_filesystem_path(path, force=True), ignore_errors=False)
    except OSError as exc:
        deleted.append({"path": str(path), "skipped": True, "reason": f"os_error:{exc}", "bytes": nbytes})
        return False
    deleted.append(
        {
            "path": str(path),
            "deleted": True,
            "deleted_at": utc_now(),
            "reason": reason,
            "bytes": nbytes,
            "gb": human_gb(nbytes),
        }
    )
    return True


def _snapshot_phase_budget(budget: InventoryBudget) -> InventoryBudget:
    """Give one complete tree inventory its own quota within one deadline."""

    phase_budget = InventoryBudget(
        timeout_seconds=budget.timeout_seconds,
        max_items=budget.max_items,
        max_hash_bytes=budget.max_hash_bytes,
        started=budget.started,
    )
    if budget.failure:
        phase_budget.failure = dict(budget.failure)
    return phase_budget


def _record_snapshot_failure(budget: InventoryBudget, phase_budget: InventoryBudget) -> None:
    """Carry a failed inventory proof into the enclosing fail-closed report."""

    if phase_budget.failure and not budget.failure:
        budget.items_seen = phase_budget.items_seen
        budget.hashed_bytes = phase_budget.hashed_bytes
        budget.failure = dict(phase_budget.failure)


def _entry_path(entry: dict) -> Path:
    raw_value = str(entry.get("path") or "").strip()
    if not raw_value:
        raise ValueError(f"artifact entry {entry.get('id')} has no path")
    raw = Path(raw_value)
    if not raw.is_absolute():
        raw = WORK_ROOT / raw
    # Registry reconciliation is read-only and may contain old MISSING paths
    # or paths below a very large tree.  ``Path.resolve()`` performs Windows
    # filesystem final-path lookups and was the second unbounded choke point
    # after recursive inventory.  Normalize lexically here; deletion still
    # goes through cleanup_target(), which performs the real safety check.
    return Path(os.path.abspath(os.fspath(raw)))


def _registered_keep_blocker(path: Path, entries: list[dict]) -> dict | None:
    """Find any live non-disposable claim on a deletion root or its descendants."""

    target = _absolute_path(path)
    if not isinstance(entries, list):
        return {"id": "malformed_registry", "lifecycle": "UNKNOWN", "reason": "registry_entries_not_a_list"}
    # A MISSING claim whose path was rebuilt is superseded when a live DISPOSABLE record registers that exact path
    # (rebuildable output re-registered for disposal); it is no longer a stale claim that blocks the deletion.
    disposable_paths: set[Path] = set()
    for entry in entries:
        if isinstance(entry, dict) and str(entry.get("lifecycle") or entry.get("state") or "").upper().strip() == "DISPOSABLE":
            try:
                disposable_paths.add(_entry_path(entry))
            except (KeyError, TypeError, ValueError, OSError):
                pass
    for entry in entries:
        if not isinstance(entry, dict):
            return {"id": "malformed_registry_entry", "lifecycle": "UNKNOWN", "reason": "registry_entry_not_an_object"}
        lifecycle_raw = str(entry.get("lifecycle") or entry.get("state") or "").upper().strip()
        status = str(entry.get("status") or "").upper().strip()
        if lifecycle_raw:
            lifecycle = lifecycle_raw if lifecycle_raw in LIFECYCLE_STATES else "UNKNOWN"
        else:
            lifecycle = status if status in LIFECYCLE_STATES else ("RETAINED" if status == "ACTIVE" else "UNKNOWN")
        try:
            keeper = _entry_path(entry)
        except (KeyError, TypeError, ValueError, OSError):
            return {**entry, "lifecycle": "UNKNOWN", "reason": "registered_claim_path_invalid"}
        if lifecycle == "DISPOSABLE":
            continue
        related = keeper == target or target in keeper.parents
        exists = os.path.lexists(keeper)
        if lifecycle == "MISSING":
            if related and exists and keeper not in disposable_paths:
                return {**entry, "lifecycle": "STALE", "reason": "missing_claim_path_still_exists"}
            continue
        if related and exists:
            return {**entry, "lifecycle": lifecycle}
    return None


def _absolute_path(path: Path) -> Path:
    """Normalize a local path without a Windows final-path filesystem call."""

    return Path(os.path.abspath(os.fspath(path)))


def _path_key(path: Path) -> str:
    """Return a cheap normalized key for exact/ancestor path lookups."""

    return os.path.normcase(os.path.abspath(os.fspath(path)))


class _PathEntryIndex:
    """Index registry paths for O(depth) ownership/lifecycle lookups.

    The old metrics path scanned every registry entry for every inventory item.
    Keeping exact path maps and walking only the candidate's ancestors avoids
    that inventory-size by registry-size cross-product while preserving the
    longest-path-wins semantics.
    """

    def __init__(
        self,
        entries: list[dict],
        *,
        budget: InventoryBudget | None = None,
        phase: str = "reconciliation",
    ) -> None:
        self.budget = budget
        self.phase = phase
        self.exact: dict[str, tuple[Path, dict]] = {}
        self.disposable: dict[str, tuple[Path, dict]] = {}
        for entry in entries:
            if budget is not None:
                budget.check_deadline(
                    Path(str(entry.get("path") or "<missing-path>")),
                    phase=phase,
                )
            try:
                entry_path = _entry_path(entry)
            except (KeyError, TypeError, ValueError, OSError):
                continue
            key = _path_key(entry_path)
            self.exact.setdefault(key, (entry_path, entry))
            if str(entry.get("lifecycle") or "").upper() == "DISPOSABLE":
                self.disposable.setdefault(key, (entry_path, entry))

    def exact_entry(self, path: Path) -> dict | None:
        item = self.exact.get(_path_key(path))
        return item[1] if item is not None else None

    def scoped_entry(self, path: Path, *, allow_disposable_parent: bool = True) -> dict | None:
        resolved = _absolute_path(path)
        if self.budget is not None:
            self.budget.check_deadline(resolved, phase=self.phase)
        item = self.exact.get(_path_key(resolved))
        if item is not None:
            return item[1]
        if not allow_disposable_parent:
            return None
        for parent in resolved.parents:
            if self.budget is not None:
                self.budget.check_deadline(parent, phase=self.phase)
            item = self.disposable.get(_path_key(parent))
            if item is not None:
                return item[1]
        return None

    def lifecycle_for(self, path: Path) -> str | None:
        resolved = _absolute_path(path)
        for candidate in (resolved, *resolved.parents):
            if self.budget is not None:
                self.budget.check_deadline(candidate, phase=self.phase)
            item = self.exact.get(_path_key(candidate))
            if item is not None:
                return str(item[1].get("lifecycle") or "UNKNOWN").upper()
        return None


def _rel_path(path: Path) -> str:
    try:
        return str(_absolute_path(path).relative_to(_absolute_path(WORK_ROOT))).replace("\\", "/")
    except ValueError:
        return str(_absolute_path(path))


def _normalized_physical_path(path: Path) -> str:
    """Return a case/separator-normalized absolute path for stable IDs."""

    resolved = Path(path).expanduser().resolve()
    return os.path.normcase(str(resolved)).replace("\\", "/")


def _stable_path_artifact_id(prefix: str, path: Path) -> str:
    """Namespace an artifact ID by its physical path without migrating history.

    The digest prevents collisions between worktrees while the readable path
    namespace keeps the registry entry auditable.  ``register_artifact`` still
    owns the strict ID-to-path guard for every registration.
    """

    normalized = _normalized_physical_path(path)
    digest = hashlib.sha256(normalized.encode("utf-8", "surrogatepass")).hexdigest()
    namespace = normalized.replace(":", "").replace("/", "_")
    return f"{prefix}:pathns:{digest}:{namespace}"


def _legacy_disposable_paths() -> set[str]:
    """Return the explicitly audited pre-registry allowlist.

    These entries are migration-only.  New tests must register their output
    with lifecycle=DISPOSABLE instead of relying on names or age.
    """

    paths = set(DELETE_DIR_NAMES) | set(EXTRA_DELETE_PATHS)
    for pattern in EXTRA_DELETE_GLOBS:
        for path in WORK_ROOT.glob(pattern):
            paths.add(_rel_path(path))
    return paths


def _is_explicit_keep(path: Path) -> bool:
    rel = _rel_path(path)
    if rel == "game_copy" or rel.startswith("game_copy/"):
        return True
    if rel in KEEP_PATHS:
        return True
    return any(rel.startswith(item.rstrip("/") + "/") for item in KEEP_PATHS)


def snapshot_tree(
    root: Path = WORK_ROOT,
    *,
    include_protected: bool = False,
    budget: InventoryBudget | None = None,
    include_hashes: bool = True,
    skip_retained: bool = False,
) -> dict:
    """Return a recursive, non-mutating inventory with cheap file signatures.

    Protected canonical game data is represented by its root only.  This keeps
    every runner bounded on the multi-gigabyte fixture while still detecting
    unregistered nested output in normal test scopes.
    """

    budget = _new_inventory_budget(budget)
    root = _absolute_path(Path(root).expanduser())
    root_abs = os.path.abspath(os.fspath(root))
    root_text = os.path.normcase(root_abs)
    result: dict[str, dict] = {}
    errors: list[dict] = []
    if not root.exists():
        return {
            "root": str(root),
            "items": result,
            "errors": errors,
            "complete": True,
            "inventory": budget.report(),
        }
    pending = [root]
    while pending:
        current = pending.pop()
        try:
            budget.check(current)
            if not _filesystem_path(current).is_dir():
                continue
            entries = os.scandir(_filesystem_path(current))
        except (InventoryFailure, OSError) as exc:
            errors.append(_inventory_error(current, exc))
            if isinstance(exc, InventoryFailure):
                break
            continue
        try:
            with entries:
                for entry in entries:
                    child = current / entry.name
                    try:
                        budget.check(child)
                        # ``os.scandir`` is rooted at an absolute path here;
                        # keep the lexical entry path instead of resolving it
                        # through the Windows filesystem for every item.
                        resolved = child
                        stat = entry.stat(follow_symlinks=False)
                        if entry.is_symlink():
                            kind = "symlink"
                        elif entry.is_dir(follow_symlinks=False):
                            kind = "directory"
                        else:
                            kind = "file"
                        resolved_abs = os.fspath(resolved)
                        resolved_text = os.path.normcase(resolved_abs)
                        root_prefix = root_text.rstrip("\\/") + os.sep
                        if resolved_text == root_text:
                            rel = ""
                        elif resolved_text.startswith(root_prefix):
                            rel = resolved_abs[len(root_abs.rstrip("\\/")) + 1 :].replace("\\", "/")
                        else:
                            raise ValueError(f"inventory entry escaped root: {resolved}")
                        item = {
                            "path": str(resolved),
                            "relative_path": rel,
                            "kind": kind,
                            "bytes": int(stat.st_size) if kind == "file" else 0,
                            "mtime_ns": int(
                                getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1_000_000_000))
                            ),
                        }
                        if (
                            include_hashes
                            and kind == "file"
                            and stat.st_size <= DEFAULT_HASH_MAX_BYTES
                            and budget.reserve_hash(stat.st_size)
                        ):
                            import hashlib

                            digest = hashlib.sha256()
                            with _filesystem_path(child).open("rb") as fh:
                                while True:
                                    # Hash blocks are work within one
                                    # filesystem item; they must consume the
                                    # shared deadline but not inflate the
                                    # item-count guard by file size.
                                    budget.check_deadline(child, phase="inventory_hash")
                                    block = fh.read(1024 * 1024)
                                    if not block:
                                        break
                                    digest.update(block)
                            item["sha256"] = digest.hexdigest()
                        result[rel] = item
                        protected = kind == "directory" and is_protected_path(resolved)
                        retained = kind == "directory" and _is_explicit_keep(resolved)
                        if kind == "directory" and (
                            include_protected
                            or (not protected and not (skip_retained and retained))
                        ):
                            pending.append(child)
                    except (InventoryFailure, OSError, ValueError) as exc:
                        errors.append(_inventory_error(child, exc))
                        if isinstance(exc, InventoryFailure):
                            break
        except OSError as exc:
            errors.append(_inventory_error(current, exc))
        if budget.failure:
            break
    return {
        "root": str(root),
        "items": result,
        "errors": errors,
        "complete": not errors and budget.failure is None,
        "inventory": budget.report(),
    }


def _report_inventory_snapshot(snapshot: dict | None) -> dict | None:
    """Keep inventory status and a stable digest, not every repeated path row."""

    if snapshot is None:
        return None
    report = dict(snapshot)
    for name in ("items", "root_inventory"):
        values = report.pop(name, None)
        if not isinstance(values, (dict, list)):
            if values is not None:
                report[name] = values
            continue
        digest = hashlib.sha256()
        if isinstance(values, dict):
            rows = ((key, values[key]) for key in sorted(values))
            count = len(values)
            for key, value in rows:
                payload = json.dumps(
                    [key, value], ensure_ascii=False, sort_keys=True, separators=(",", ":")
                ).encode("utf-8")
                digest.update(len(payload).to_bytes(8, "big"))
                digest.update(payload)
        else:
            count = len(values)
            for index, value in enumerate(values):
                payload = json.dumps(
                    [index, value], ensure_ascii=False, sort_keys=True, separators=(",", ":")
                ).encode("utf-8")
                digest.update(len(payload).to_bytes(8, "big"))
                digest.update(payload)
        report[f"{name}_count"] = count
        report[f"{name}_sha256"] = digest.hexdigest().upper()
        report[f"{name}_omitted"] = True
    return report


def _compact_report_records(report: dict, names: tuple[str, ...]) -> None:
    """Bound duplicated registry rows in reports; the canonical registry keeps full records."""

    for name in names:
        records = report.get(name)
        if not isinstance(records, list) or len(records) <= REPORT_INLINE_RECORD_LIMIT:
            continue
        digest = hashlib.sha256()
        for record in records:
            payload = json.dumps(
                record, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
            digest.update(len(payload).to_bytes(8, "big"))
            digest.update(payload)
        report[name] = records[:REPORT_INLINE_RECORD_LIMIT]
        report[f"{name}_summary"] = {
            "count": len(records),
            "sha256": digest.hexdigest().upper(),
            "included": REPORT_INLINE_RECORD_LIMIT,
            "omitted": True,
        }


def scan_root_inventory(
    *,
    recursive: bool = True,
    budget: InventoryBudget | None = None,
    snapshot: dict | None = None,
) -> list[dict]:
    """Inventory _work, including nested paths, without mutation."""

    if not WORK_ROOT.is_dir():
        return []
    if recursive:
        snap = snapshot or snapshot_tree(WORK_ROOT, budget=budget)
        return [snap["items"][key] for key in sorted(snap["items"])]
    output: list[dict] = []
    budget = _new_inventory_budget(budget)
    for path in sorted(WORK_ROOT.iterdir(), key=lambda item: item.name.lower()):
        budget.check(path)
        output.append(
            {
                "path": str(path.resolve()),
                "relative_path": _rel_path(path),
                "kind": "directory" if path.is_dir() else "file",
                "bytes": _bounded_dir_size(path, budget),
            }
        )
    return output


COLD_MISSING_REVIEW_REASON = "cold_missing_records_need_review"


def _epoch_blocking_metadata_issues(reconciled: dict) -> list[dict]:
    """Registry metadata problems that block an epoch plan/transition.

    The compacted (gzip) cold history keeps its original MISSING provenance immutable and authenticated; those records stay REVIEW_REQUIRED for the
    cleanup report (they are not deletion receipts and are never promoted), exactly like the live MISSING records before compaction, which never
    blocked an epoch step.  Every OTHER metadata issue (invalid cold archive, hash/count mismatch, malformed entry, ...) still blocks.
    """

    return [issue for issue in (reconciled.get("metadata_issues") or []) if issue.get("reason") != COLD_MISSING_REVIEW_REASON]


def _reconcile_registry_impl(
    *,
    persist: bool = False,
    budget: InventoryBudget | None = None,
    inventory: dict | None = None,
    measure_sizes: bool = False,
) -> dict:
    """Reconcile registry entries and root artifacts without guessing deletes."""

    from work_paths import lifecycle_for_entry, _save_manifest

    budget = _new_inventory_budget(budget)
    inventory_snapshot = inventory or snapshot_tree(
        WORK_ROOT,
        budget=budget,
        include_hashes=False,
        skip_retained=True,
    )
    inventory_errors = list(inventory_snapshot.get("errors") or [])
    manifest, _raw_manifest, registry_errors = _strict_registry_snapshot()
    entries_value = manifest.get("artifacts")
    entries = entries_value if isinstance(entries_value, list) else []
    by_path: dict[str, dict] = {}
    normalized: list[dict] = []
    updates: list[dict] = []
    seen_ids: set[str] = set()
    metadata_issues: list[dict] = [
        {"path": str(MANIFEST_PATH), "reason": reason} for reason in registry_errors
    ]
    cold_pending = sum(ref.get("unresolved_missing", 0) for ref in manifest.get("cold_records", []))
    if cold_pending:
        metadata_issues.append({"path": str(MANIFEST_PATH), "reason": COLD_MISSING_REVIEW_REASON, "count": cold_pending})
    if not isinstance(entries_value, list):
        metadata_issues.append({"path": str(MANIFEST_PATH), "reason": "registry_artifacts_not_a_list"})
    if "archive" in manifest and not isinstance(manifest.get("archive"), list):
        metadata_issues.append({"path": str(MANIFEST_PATH), "reason": "registry_archive_not_a_list"})
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            metadata_issues.append({"path": str(MANIFEST_PATH), "index": index, "reason": "registry_entry_not_an_object"})
            continue
        budget.check_deadline(Path(str(entry.get("path") or "<missing-path>")), phase="reconciliation")
        item = dict(entry)
        artifact_id = str(item.get("id") or "").strip()
        if not artifact_id:
            metadata_issues.append({"path": str(MANIFEST_PATH), "index": index, "reason": "registry_entry_missing_id"})
        elif artifact_id in seen_ids:
            metadata_issues.append({"id": artifact_id, "path": item.get("path"), "index": index, "reason": "registry_entry_duplicate_id"})
        else:
            seen_ids.add(artifact_id)
        raw_lifecycle = str(item.get("lifecycle") or "").upper().strip()
        if raw_lifecycle and raw_lifecycle not in LIFECYCLE_STATES:
            metadata_issues.append({"id": artifact_id or None, "path": item.get("path"), "reason": "registry_entry_invalid_lifecycle"})
            lifecycle = "UNKNOWN"
        else:
            lifecycle = lifecycle_for_entry(item)
        try:
            path = _entry_path(item)
        except (KeyError, TypeError, ValueError, OSError) as exc:
            metadata_issues.append({"id": item.get("id"), "path": item.get("path"), "reason": "registered_claim_path_invalid", "error": str(exc)})
            continue
        try:
            exists = os.path.lexists(path)
        except (OSError, ValueError) as exc:
            metadata_issues.append({"id": item.get("id"), "path": str(path), "reason": "registered_claim_stat_failed", "error": str(exc)})
            continue
        if path == _absolute_path(MANIFEST_PATH):
            # The registry is itself a retained control-plane artifact.  An
            # older cleanup run may have recorded it as inventory UNKNOWN;
            # normalize that legacy state instead of reporting the registry
            # as an unregistered output on every subsequent dry-run.
            lifecycle = "RETAINED"
            item["owner"] = str(item.get("owner") or "cleanup_work_artifacts.py")
            item["purpose"] = str(item.get("purpose") or "artifact lifecycle registry")
        if not exists and lifecycle in {"PROTECTED", "RETAINED", "DISPOSABLE", "UNKNOWN"}:
            lifecycle = "MISSING"
        if exists and _path_is_under(path, WORK_ROOT) and _is_explicit_keep(path):
            lifecycle = "PROTECTED" if _rel_path(path) == "game_copy" or _rel_path(path).startswith("game_copy/") else lifecycle
        item["lifecycle"] = lifecycle
        item["status"] = "ACTIVE" if lifecycle in {"PROTECTED", "RETAINED", "DISPOSABLE", "UNKNOWN"} else lifecycle
        if not str(item.get("owner") or "").strip():
            metadata_issues.append({"id": item.get("id"), "path": str(path), "reason": "missing_owner"})
        if not str(item.get("purpose") or "").strip():
            metadata_issues.append({"id": item.get("id"), "path": str(path), "reason": "missing_purpose"})
        item["owner"] = str(item.get("owner") or item.get("created_by") or "unknown")
        item["purpose"] = str(item.get("purpose") or "unclassified artifact; manual review required")
        ambient = {
            "scope_id": str(item.get("scope_id") or "legacy"),
            "run_id": str(item.get("run_id") or item.get("scope_id") or "legacy"),
            "scope_root": str(item.get("scope_root") or WORK_ROOT.resolve()),
        }
        item.setdefault("scope_id", ambient["scope_id"])
        item.setdefault("run_id", ambient["run_id"])
        item.setdefault("scope_root", ambient["scope_root"])
        if not isinstance(item.get("provenance"), dict):
            metadata_issues.append({"id": item.get("id"), "path": str(path), "reason": "missing_provenance"})
            item["provenance"] = {
                "scope_id": item["scope_id"],
                "run_id": item["run_id"],
                "scope_root": item["scope_root"],
                "registered_by": str(item.get("created_by") or "cleanup_work_artifacts.py"),
            }
        if exists and not measure_sizes and path.is_file() and not budget.failure:
            try:
                budget.check(path)
                item["bytes"] = int(path.stat().st_size)
            except (InventoryFailure, OSError) as exc:
                inventory_errors.append(_inventory_error(path, exc))
        elif exists and measure_sizes and not budget.failure:
            try:
                item["bytes"] = _bounded_dir_size(path, budget)
            except (InventoryFailure, OSError) as exc:
                inventory_errors.append(_inventory_error(path, exc))
        normalized.append(item)
        if _path_is_under(path, WORK_ROOT):
            by_path[str(path)] = item
        if item.get("lifecycle") != lifecycle_for_entry(entry) or item.get("bytes") != entry.get("bytes"):
            updates.append({"id": item.get("id"), "path": str(path), "lifecycle": lifecycle})

    metadata_bad_ids = {str(item.get("id")) for item in metadata_issues if item.get("id")}
    for item in normalized:
        if str(item.get("id")) in metadata_bad_ids:
            item["lifecycle"] = "UNKNOWN"
            item["status"] = "ACTIVE"

    registered_relative_paths: set[str] = set()
    for entry in normalized:
        budget.check_deadline(Path(str(entry.get("path") or "<missing-path>")), phase="reconciliation")
        if not entry.get("path"):
            continue
        entry_path = _entry_path(entry)
        if _path_is_under(entry_path, WORK_ROOT):
            registered_relative_paths.add(_rel_path(entry_path).rstrip("/"))

    unknown: list[dict] = []
    known_roots: set[str] = set()
    root_inventory = [
        inventory_snapshot["items"][key]
        for key in sorted(inventory_snapshot.get("items") or {})
    ]
    manifest_path = _absolute_path(MANIFEST_PATH)
    work_root = _absolute_path(WORK_ROOT)
    for path in root_inventory:
        budget.check_deadline(Path(str(path.get("path") or WORK_ROOT)), phase="reconciliation")
        root_rel = path["relative_path"]
        root_path = _absolute_path(WORK_ROOT / root_rel)
        root_key = str(root_path)
        if root_key == str(manifest_path):
            known_roots.add(root_rel)
            continue
        if root_rel == REGISTRY_LOCK_GUARD_NAME and path["kind"] == "file" and int(path.get("bytes") or 0) == 0:
            known_roots.add(root_rel)                                   # registry control file, not an unregistered artifact
            continue
        if root_key in by_path:
            known_roots.add(root_rel)
            continue
        covered = False
        parts = root_rel.split("/")
        for index in range(len(parts), 0, -1):
            if "/".join(parts[:index]) in registered_relative_paths:
                covered = True
                break
        if covered:
            known_roots.add(root_rel)
            continue
        protected_root = root_rel == "game_copy" or root_rel.startswith("game_copy/")
        retained_root = _is_explicit_keep(root_path)
        unknown.append(
            {
                "id": f"inventory:{root_rel}",
                "path": str(root_path),
                "relative_path": root_rel,
                "kind": path["kind"],
                "owner": "unknown",
                "purpose": "canonical game fixture" if protected_root else ("explicit retained registry/report path" if retained_root else "unregistered root artifact; manual review required"),
                "lifecycle": "PROTECTED" if protected_root else ("RETAINED" if retained_root else "UNKNOWN"),
                "status": "ACTIVE",
                "bytes": path["bytes"],
                "scope_id": "inventory",
                "run_id": "inventory",
                "scope_root": str(work_root),
                "provenance": {
                    "scope_id": "inventory",
                    "run_id": "inventory",
                    "scope_root": str(work_root),
                    "registered_by": "cleanup_work_artifacts.py",
                },
            }
        )

    inventory_complete = bool(
        inventory_snapshot.get("complete", True)
        and not inventory_errors
        and budget.failure is None
    )
    if persist and inventory_complete and not metadata_issues:
        manifest["version"] = 2
        manifest["schema_version"] = 2
        manifest["artifacts"] = normalized + [item for item in unknown if item["id"] not in {x.get("id") for x in normalized}]
        _save_manifest(manifest)
    return {
        "manifest": manifest,
        "entries": normalized,
        "unknown": unknown,
        "updates": updates,
        "metadata_issues": metadata_issues,
        "root_inventory": root_inventory,
        "inventory": inventory_snapshot,
        "inventory_complete": inventory_complete,
        "inventory_errors": inventory_errors,
    }


def _incomplete_reconciliation(inventory: dict, budget: InventoryBudget) -> dict:
    """Return a non-mutating registry view after a bounded failure."""

    from work_paths import _load_manifest

    try:
        manifest = _load_manifest()
        registry_read_error = None
    except (OSError, ValueError) as exc:
        manifest = {}
        registry_read_error = str(exc)
    if not isinstance(manifest, dict):
        manifest = {}
    raw_entries = manifest.get("artifacts", [])
    entries = [dict(item) for item in raw_entries if isinstance(item, dict)] if isinstance(raw_entries, list) else []
    failure = dict(budget.failure or {
        "status": "ERROR",
        "reason": "reconciliation_incomplete",
    })
    return {
        "manifest": manifest,
        "entries": entries,
        "unknown": [],
        "updates": [],
        "metadata_issues": (
            [{"path": str(MANIFEST_PATH), "reason": "registry_artifacts_not_a_list"}]
            if not isinstance(raw_entries, list)
            else ([{"path": str(MANIFEST_PATH), "reason": "registry_manifest_invalid", "error": registry_read_error}] if registry_read_error else [])
        ),
        "root_inventory": [
            inventory.get("items", {}).get(key)
            for key in sorted(inventory.get("items", {}))
            if inventory.get("items", {}).get(key) is not None
        ],
        "inventory": inventory,
        "inventory_complete": False,
        "inventory_errors": [failure],
    }


def reconcile_registry(
    *,
    persist: bool = False,
    budget: InventoryBudget | None = None,
    inventory: dict | None = None,
    measure_sizes: bool = False,
) -> dict:
    """Reconcile the registry and return a terminal bounded failure view."""

    budget = _new_inventory_budget(budget)
    try:
        return _reconcile_registry_impl(
            persist=persist,
            budget=budget,
            inventory=inventory,
            measure_sizes=measure_sizes,
        )
    except InventoryFailure:
        snapshot = inventory or {
            "root": str(WORK_ROOT),
            "items": {},
            "errors": [],
            "complete": False,
            "inventory": budget.report(),
        }
        return _incomplete_reconciliation(snapshot, budget)


def _candidate_entries(reconciled: dict, *, registered_only: bool = False) -> list[dict]:
    candidates: dict[str, dict] = {}
    for entry in reconciled["entries"]:
        if entry.get("lifecycle") == "DISPOSABLE":
            if not entry.get("path"):
                continue
            try:
                path = _entry_path(entry)
            except (KeyError, TypeError, ValueError, OSError):
                continue
            if os.path.lexists(path):
                candidates[str(path)] = {"path": path, "id": entry.get("id"), "reason": "registered_disposable"}
    if not registered_only:
        # Migration allowlist is explicit and path-based; no wildcard age/name
        # inference is allowed for new artifacts.
        for rel in _legacy_disposable_paths():
            path = (WORK_ROOT / rel).resolve()
            if path.exists():
                candidates.setdefault(str(path), {"path": path, "id": f"legacy:{rel}", "reason": "audited_legacy_allowlist"})
    return sorted(candidates.values(), key=lambda item: str(item["path"]))


def consolidate_evidence() -> list[str]:
    """Copy explicitly named reports into the retained evidence directory."""
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    copied = []
    sources = [
        WORK_ROOT / "reports" / "summary.json",
        WORK_ROOT / "reports" / "coverage.json",
        WORK_ROOT / "reports" / "fingerprint.json",
        WORK_ROOT / "reports" / "verification.json",
        WORK_ROOT / "reports" / "import_report.txt",
    ]
    for src in sources:
        if not src.is_file():
            continue
        dest = EVIDENCE / src.name
        if src.resolve() != dest.resolve():
            shutil.copy2(src, dest)
            copied.append(str(dest))
    # Keep at most eight explicitly produced screenshots, if any exist.
    probe = WORK_ROOT / "screenshots"
    shot_dir = EVIDENCE / "screenshots"
    shot_dir.mkdir(exist_ok=True)
    if probe.is_dir():
        for src in sorted(probe.glob("*.png"))[:8]:
            if src.is_file():
                shutil.copy2(src, shot_dir / src.name)
                copied.append(str(shot_dir / src.name))
    (EVIDENCE / "README.txt").write_text(
        "Evidence kept after workspace cleanup.\n"
        "Reports and representative screenshots are retained only when explicitly supplied.\n",
        encoding="utf-8",
    )
    register_artifact(
        artifact_id="retained_evidence",
        path=EVIDENCE,
        kind="evidence",
        created_by="cleanup_work_artifacts.py",
        purpose="Retained evidence after cleanup",
        status="ACTIVE",
    )
    return copied


def _size_snapshot(
    *,
    budget: InventoryBudget | None = None,
    timeout_seconds: float | None = None,
    max_items: int | None = None,
    inventory: dict | None = None,
) -> dict:
    """Build a size snapshot without creating a report file."""

    budget = _new_inventory_budget(
        budget,
        timeout_seconds=timeout_seconds,
        max_items=max_items,
    )
    # Cleanup owns _work, not the whole development checkout.  Scanning ROOT
    # here used to recurse through the entire historical workspace before the
    # registry could even be reconciled.  Keep the dev-root field for schema
    # compatibility, but make its intentionally unscanned state explicit.
    dev_total = {
        "path": str(ROOT),
        "bytes": None,
        "gb": None,
        "children": [],
        "complete": False,
        "status": "NOT_SCANNED",
        "reason": "cleanup_scope_is_work_root",
    }
    if inventory is None:
        work = size_tree(WORK_ROOT, depth=0, budget=budget, skip_retained=True)
    else:
        total = sum(
            int(item.get("bytes") or 0)
            for item in (inventory.get("items") or {}).values()
            if item.get("kind") == "file"
        )
        work = {
            "path": str(WORK_ROOT),
            "bytes": total,
            "gb": human_gb(total),
            "children": [],
            "complete": bool(inventory.get("complete", False)),
            "inventory": inventory.get("inventory") or budget.report(),
        }
        if inventory.get("errors"):
            work["errors"] = list(inventory["errors"])
    return {
        "utc": utc_now(),
        "dev_root": str(ROOT),
        "work_root": str(WORK_ROOT),
        "dev_total_gb": None,
        "work_total_gb": work["gb"] if work.get("complete") else None,
        "work": work,
        "inventory": budget.report(),
    }


_LIFECYCLE_STATES = ("PROTECTED", "RETAINED", "DISPOSABLE", "UNKNOWN", "MISSING", "STALE")


def _snapshot_lifecycle_metrics(
    snapshot: dict | None,
    reconciled: dict | None,
    *,
    budget: InventoryBudget | None = None,
) -> dict:
    """Return bounded, machine-readable size/lifecycle evidence for a snapshot.

    File bytes come from the actual inventory, while registry counts also
    include MISSING/STALE entries that are intentionally absent from that
    inventory.  Duplicate bytes are measured only for files with an exact
    bounded SHA-256 signature; un-hashed large files are not guessed.
    """

    snapshot = snapshot or {}
    items = snapshot.get("items") or {}
    entries: list[dict] = []
    if reconciled:
        entries.extend(item for item in reconciled.get("entries", []) if isinstance(item, dict))
        entries.extend(item for item in reconciled.get("unknown", []) if isinstance(item, dict))

    resolved_entries: list[tuple[Path, str, dict]] = []
    for entry in entries:
        if budget is not None:
            budget.check_deadline(
                Path(str(entry.get("path") or "<missing-path>")),
                phase="lifecycle_metrics",
            )
        try:
            entry_path = _entry_path(entry)
        except (KeyError, TypeError, ValueError, OSError):
            continue
        lifecycle = str(entry.get("lifecycle") or "UNKNOWN").upper()
        if lifecycle not in _LIFECYCLE_STATES:
            lifecycle = "UNKNOWN"
        resolved_entries.append((entry_path, lifecycle, entry))
    entry_index = _PathEntryIndex(entries, budget=budget, phase="lifecycle_metrics")

    def lifecycle_for(path: Path) -> str:
        resolved = _absolute_path(path)
        if budget is not None:
            budget.check_deadline(path, phase="lifecycle_metrics")
        lifecycle = entry_index.lifecycle_for(path)
        if lifecycle in _LIFECYCLE_STATES:
            return lifecycle
        try:
            relative = _rel_path(resolved)
        except (OSError, ValueError):
            relative = ""
        if relative == "game_copy" or relative.startswith("game_copy/"):
            return "PROTECTED"
        if relative in KEEP_PATHS or any(
            relative.startswith(str(keep).rstrip("/") + "/") for keep in KEEP_PATHS
        ):
            return "RETAINED"
        return "UNKNOWN"

    files_by = {state: 0 for state in _LIFECYCLE_STATES}
    dirs_by = {state: 0 for state in _LIFECYCLE_STATES}
    bytes_by = {state: 0 for state in _LIFECYCLE_STATES}
    duplicate_groups: dict[tuple[str, int], list[tuple[str, str]]] = {}
    hashed_files = 0
    total_files = 0
    total_dirs = 0
    total_bytes = 0
    for item in items.values():
        if not isinstance(item, dict):
            continue
        if budget is not None:
            budget.check_deadline(Path(str(item.get("path") or WORK_ROOT)), phase="lifecycle_metrics")
        kind = str(item.get("kind") or "")
        path = Path(str(item.get("path") or ""))
        lifecycle = lifecycle_for(path)
        if kind == "file":
            total_files += 1
            size = max(0, int(item.get("bytes") or 0))
            total_bytes += size
            files_by[lifecycle] += 1
            bytes_by[lifecycle] += size
            digest = str(item.get("sha256") or "")
            if digest:
                hashed_files += 1
                duplicate_groups.setdefault((digest, size), []).append(
                    (str(path), lifecycle)
                )
        elif kind == "directory":
            total_dirs += 1
            dirs_by[lifecycle] += 1

    duplicate_group_count = 0
    duplicate_bytes = 0
    for (_digest, size), files in duplicate_groups.items():
        if len(files) > 1:
            duplicate_group_count += 1
            duplicate_bytes += size * (len(files) - 1)

    registry_counts = {state: 0 for state in _LIFECYCLE_STATES}
    registry_bytes = {state: 0 for state in _LIFECYCLE_STATES}
    registry_status_counts: dict[str, int] = {}
    for _path, lifecycle, entry in resolved_entries:
        registry_counts[lifecycle] += 1
        status = str(entry.get("status") or "ACTIVE").upper()
        registry_status_counts[status] = registry_status_counts.get(status, 0) + 1
        try:
            registry_bytes[lifecycle] += max(0, int(entry.get("bytes") or 0))
        except (TypeError, ValueError):
            pass
    missing_entries = [entry for _path, lifecycle, entry in resolved_entries if lifecycle == "MISSING"]
    expected_missing, unexpected_missing = _split_missing(missing_entries)
    unresolved_registry_counts = {
        "UNKNOWN": registry_counts["UNKNOWN"],
        "MISSING": len(unexpected_missing),
        "STALE": registry_counts["STALE"],
    }

    archived_counts: dict[str, int] = {}
    if reconciled and isinstance(reconciled.get("manifest"), dict):
        for item in reconciled["manifest"].get("archive", []) or []:
            if not isinstance(item, dict):
                continue
            state = str(item.get("lifecycle_before_archive") or item.get("lifecycle") or "UNKNOWN").upper()
            archived_counts[state] = archived_counts.get(state, 0) + 1

    return {
        "file_count": total_files,
        "directory_count": total_dirs,
        "total_bytes": total_bytes,
        "bytes_by_lifecycle": bytes_by,
        "file_count_by_lifecycle": files_by,
        "directory_count_by_lifecycle": dirs_by,
        "disposable_bytes": bytes_by["DISPOSABLE"],
        "retained_bytes": bytes_by["RETAINED"],
        "protected_bytes": bytes_by["PROTECTED"],
        "unknown_bytes": bytes_by["UNKNOWN"],
        "registry_counts": registry_counts,
        "expected_missing_count": len(expected_missing),
        "unexpected_missing_count": len(unexpected_missing),
        "unresolved_registry_counts": unresolved_registry_counts,
        "registry_status_counts": registry_status_counts,
        "archived_registry_counts": archived_counts,
        "archived_registry_count": sum(archived_counts.values()),
        "active_registry_count": registry_status_counts.get("ACTIVE", 0),
        "registry_bytes_by_lifecycle": registry_bytes,
        "duplicate_measurement": {
            "status": "MEASURED_BOUNDED" if hashed_files else "NOT_MEASURED",
            "hashed_file_count": hashed_files,
            "duplicate_groups": duplicate_group_count,
            "duplicate_bytes": duplicate_bytes,
            "scope": "exact sha256 and size only; large/unhashed files excluded",
        },
        "inventory_complete": bool(snapshot.get("complete", True)),
        "locked_count": 0,
    }


def _entry_for_path(entries: list[dict], path: Path) -> dict | None:
    key = _path_key(path)
    for entry in entries:
        try:
            if _path_key(_entry_path(entry)) == key:
                return entry
        except (KeyError, TypeError, ValueError, OSError):
            continue
    return None


def _state_groups(entries: list[dict], unknown: list[dict]) -> dict[str, list[dict]]:
    groups = {state: [] for state in ("PROTECTED", "RETAINED", "DISPOSABLE", "UNKNOWN", "MISSING", "STALE")}
    for entry in entries + unknown:
        groups.setdefault(str(entry.get("lifecycle") or "UNKNOWN"), []).append(entry)
    return groups


_DELETION_PROVENANCE_FIELDS = {
    "schema_version",
    "deleted_at",
    "deleted_by",
    "reason",
    "path",
    "scope_id",
    "run_id",
    "scope_root",
    "evidence_source",
    "result",
}


def _valid_deletion_provenance(entry: dict) -> bool:
    proof = entry.get("deletion_provenance")
    if not isinstance(proof, dict) or not _DELETION_PROVENANCE_FIELDS.issubset(proof):
        return False
    if any(not str(proof.get(field) or "").strip() for field in _DELETION_PROVENANCE_FIELDS - {"schema_version"}):
        return False
    try:
        return _path_key(Path(str(proof["path"]))) == _path_key(_entry_path(entry))
    except (KeyError, TypeError, ValueError, OSError):
        return False


def _split_missing(entries: list[dict]) -> tuple[list[dict], list[dict]]:
    expected: list[dict] = []
    unexpected: list[dict] = []
    for entry in entries:
        (expected if _valid_deletion_provenance(entry) else unexpected).append(entry)
    return expected, unexpected


def _proof_from_deleted_record(
    record: dict,
    *,
    entry: dict | None = None,
    deleted_by: str,
    evidence_source: str,
) -> dict:
    path = _entry_path(entry) if entry is not None else Path(str(record["path"]))
    return make_deletion_provenance(
        path=path,
        reason=str(record.get("reason") or "registered artifact cleanup"),
        deleted_by=deleted_by,
        deleted_at=str(record.get("deleted_at") or utc_now()),
        bytes_deleted=int(record.get("bytes") or 0),
        evidence_source=evidence_source,
        scope_id=str((entry or {}).get("scope_id") or ambient_scope()["scope_id"]),
        run_id=str((entry or {}).get("run_id") or ambient_scope()["run_id"]),
        scope_root=str((entry or {}).get("scope_root") or ambient_scope()["scope_root"]),
        deletion_result=str(record.get("deletion_result") or "deleted"),
    )


def backfill_missing_deletion_provenance(*, dry_run: bool = True) -> dict:
    """Attach primary historical deletion proof without hiding registry history."""

    from work_paths import _load_manifest, _save_manifest

    manifest = _load_manifest()
    history_path = WORK_ROOT / "cleanup_post_test.jsonl"
    history_by_path: dict[str, dict] = {}
    history_errors: list[dict] = []
    if history_path.is_file():
        for line_number, raw in enumerate(history_path.read_text(encoding="utf-8").splitlines(), start=1):
            if not raw.strip():
                continue
            try:
                event = json.loads(raw)
            except json.JSONDecodeError as exc:
                history_errors.append({"line": line_number, "error": str(exc)})
                continue
            for deletion in event.get("deleted") or []:
                if not isinstance(deletion, dict) or not deletion.get("deleted") or not deletion.get("path"):
                    continue
                record = dict(deletion)
                record.setdefault("deleted_at", event.get("utc"))
                record.setdefault("reason", event.get("reason"))
                history_by_path[_path_key(Path(str(record["path"])))] = record

    plans: list[dict] = []
    unresolved: list[dict] = []
    for entry in manifest.get("artifacts", []) or []:
        if str(entry.get("lifecycle") or "").upper() != "MISSING" or _valid_deletion_provenance(entry):
            continue
        try:
            entry_path = _entry_path(entry)
        except (KeyError, TypeError, ValueError, OSError) as exc:
            unresolved.append({"id": entry.get("id"), "path": entry.get("path"), "reason": f"invalid_path:{exc}"})
            continue
        record = history_by_path.get(_path_key(entry_path))
        if record is not None:
            proof = _proof_from_deleted_record(
                record,
                entry=entry,
                deleted_by="cleanup_after_test",
                evidence_source="cleanup_post_test.jsonl",
            )
        elif str(entry.get("id") or "") == "e2e_game_copy" and _path_key(entry_path) == _path_key(E2E_GAME_COPY):
            proof = make_deletion_provenance(
                path=entry_path,
                reason=str(entry.get("purpose") or "historical owner-controlled e2e disposal"),
                deleted_by="dispose_e2e_game_copy",
                deleted_at=str(entry.get("updated_at") or entry.get("created_at") or utc_now()),
                bytes_deleted=int(entry.get("bytes") or 0),
                evidence_source="historical_terminal_registry_record",
                scope_id=str(entry.get("scope_id") or "legacy"),
                run_id=str(entry.get("run_id") or "legacy"),
                scope_root=str(entry.get("scope_root") or WORK_ROOT),
                deletion_result="legacy_owner_confirmed_missing",
            )
        else:
            unresolved.append({"id": entry.get("id"), "path": str(entry_path), "reason": "no_primary_deletion_evidence"})
            continue
        plans.append({"id": entry.get("id"), "path": str(entry_path), "deletion_provenance": proof})

    if not dry_run and plans:
        by_id = {str(item["id"]): item for item in plans}
        for entry in manifest.get("artifacts", []) or []:
            plan = by_id.get(str(entry.get("id")))
            if plan is not None:
                entry["deletion_provenance"] = dict(plan["deletion_provenance"])
        _save_manifest(manifest)

    ok = not history_errors and not unresolved
    return {
        "schema_version": 1,
        "utc": utc_now(),
        "dry_run": bool(dry_run),
        "applied": not dry_run,
        "manifest_path": str(MANIFEST_PATH),
        "history_path": str(history_path),
        "planned_count": len(plans),
        "planned_records": plans,
        "unresolved_count": len(unresolved),
        "unresolved_records": unresolved,
        "history_errors": history_errors,
        "ok": ok,
        "status": "PASS" if ok else "REVIEW_REQUIRED",
    }


def _project_inventory_root() -> Path:
    """Nested canonical snapshots share their containing checkout's quota.

    This does not redirect ownership or deletion: WORK_ROOT remains local to
    the run. No environment variable can exempt a nested clone from its parent.
    """
    local = ROOT.resolve()
    inventory_root = local
    for parent in local.parents:
        relative = local.relative_to(parent).parts
        nested = (
            relative[:1] == (".scratch",)
            or relative[:3] == ("tests", "golden", "_work")
            or relative in (("RELEASE_RUN", "candidate-0.1.5", "source"), ("RELEASE_RUN", "candidate-0.1.6", "source"), ("RELEASE_RUN", "candidate-0.1.7", "source"), ("RELEASE_RUN", "candidate-0.1.8", "source"), ("RELEASE_RUN", "candidate-0.1.9", "source"), ("RELEASE_RUN", "candidate-0.1.10", "source"), ("RELEASE_RUN", "candidate-0.1.11", "source"), ("RELEASE_RUN", "candidate-0.1.12", "source"), ("RELEASE_RUN", "candidate-0.1.13", "source"))
        )
        if nested and (parent / "tests/tools/cleanup_work_artifacts.py").is_file() and (parent / "tests/lib/work_paths.py").is_file():
            inventory_root = parent
    return inventory_root


def _release_task_budget_profile(root: Path) -> tuple[int, str | None, str]:
    """Return the narrowly authorized 0.1.5 cap only while its registered scope is active."""

    requested = str(os.environ.get("VNTEXT_RELEASE_TASK_ID") or "").strip()
    if not requested:
        return PROJECT_SIZE_LIMIT_BYTES, None, "default"
    try:
        task_id, version, approval = _release_budget_spec(requested)
    except ValueError:
        return PROJECT_SIZE_LIMIT_BYTES, "unsupported_release_task_id", "default"
    if root.resolve() != ROOT.resolve():
        return _nested_release_budget_profile(root)
    manifest, _raw, errors = _strict_registry_snapshot()
    if errors:
        return PROJECT_SIZE_LIMIT_BYTES, "release_task_registry_invalid", "default"
    epoch = manifest.get("prospective_epoch")
    if not isinstance(epoch, dict) or epoch.get("status") != "ACTIVE":
        return PROJECT_SIZE_LIMIT_BYTES, "release_task_epoch_inactive", "default"
    epoch_errors = _epoch_verify_files(epoch, manifest=manifest)
    if epoch_errors:
        return PROJECT_SIZE_LIMIT_BYTES, "release_task_epoch_invalid", "default"
    budget = epoch.get("release_task_budget")
    if not isinstance(budget, dict):
        return PROJECT_SIZE_LIMIT_BYTES, "release_task_budget_missing", "default"
    expected_scope = _task_scope_path(root, task_id, version)
    state = _git_repository_state()
    if (
        budget.get("task_id") != task_id
        or budget.get("limit_bytes") != _release_task_budget_limit(task_id)
        or budget.get("owner_approval") != approval
        or budget.get("scope_path") != str(expected_scope)
        or budget.get("source_sha") != epoch.get("source_sha")
        or state.get("head") != epoch.get("source_sha")
        or state.get("dirty")
        or (root / "VERSION.txt").read_text(encoding="utf-8").strip() != version
    ):
        return PROJECT_SIZE_LIMIT_BYTES, "release_task_budget_scope_or_source_mismatch", "default"
    scope_records = []
    for item in manifest.get("artifacts", []):
        if not isinstance(item, dict):
            return PROJECT_SIZE_LIMIT_BYTES, "release_task_registry_invalid", "default"
        try:
            item_path = _entry_path(item)
        except (KeyError, TypeError, ValueError, OSError):
            return PROJECT_SIZE_LIMIT_BYTES, "release_task_registry_invalid", "default"
        if _path_key(item_path) == _path_key(expected_scope) and str(item.get("lifecycle") or "").upper() != "MISSING":
            scope_records.append(item)
    if not scope_records:
        return PROJECT_SIZE_LIMIT_BYTES, None, "terminal-default"
    if len(scope_records) != 1:
        return PROJECT_SIZE_LIMIT_BYTES, "release_task_scope_ambiguous", "default"
    entry = scope_records[0]
    lifecycle = str(entry.get("lifecycle") or "").upper()
    if lifecycle == "MISSING" and not os.path.lexists(expected_scope):
        return PROJECT_SIZE_LIMIT_BYTES, None, "terminal-default"
    if (
        lifecycle != "DISPOSABLE"
        or str(entry.get("owner") or "") != task_id
        or str(entry.get("kind") or "") != "release_task_scope"
        or str(entry.get("scope_id") or "") != task_id
        or str(entry.get("run_id") or "") != task_id
        or str(entry.get("scope_root") or "") != str(expected_scope)
    ):
        return PROJECT_SIZE_LIMIT_BYTES, "release_task_scope_not_registered_exactly", "default"
    return _release_task_budget_limit(task_id), None, task_id


def _nested_release_budget_profile(root: Path) -> tuple[int, str | None, str]:
    """Read parent authority in an isolated process; never redirect local writes."""
    task_id, version, approval = _release_budget_spec()
    if ROOT.resolve() != (root / f"RELEASE_RUN/candidate-{version}/source").resolve():
        return PROJECT_SIZE_LIMIT_BYTES, "release_task_snapshot_outside_exact_scope", "default"
    code = """import sys,json
from pathlib import Path
parent=Path(sys.argv[1]); source=Path(sys.argv[2])
sys.path[:0]=[str(parent/'tests/tools'),str(parent/'tests/lib')]
import cleanup_work_artifacts as c
print(json.dumps(c._parent_release_budget_readback(parent,source)))
"""
    try:
        result = subprocess.run(
            [sys.executable, "-S", "-B", "-c", code, str(root), str(ROOT)],
            cwd=str(root), capture_output=True, text=True, timeout=30, check=True,
            stdin=subprocess.DEVNULL,
        )
        value = json.loads(result.stdout)
        if not isinstance(value, list) or len(value) != 3:
            raise ValueError("invalid parent budget response")
        if value[0] not in (PROJECT_SIZE_LIMIT_BYTES, _release_task_budget_limit(task_id)):
            raise ValueError("invalid parent budget limit")
        return tuple(value)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        detail = f"{type(exc).__name__}: {exc}"
        stderr = getattr(exc, "stderr", "")
        if stderr:
            detail += f"; stderr={str(stderr)[:400]}"
        return PROJECT_SIZE_LIMIT_BYTES, f"release_task_parent_budget_unverifiable: {detail[:700]}", "default"


def _parent_release_budget_readback(parent: Path, source: Path) -> tuple[int, str | None, str]:
    """Executed by the parent's canonical helper; reads authority without mutation."""
    task_id, version, approval = _release_budget_spec()
    refused = (PROJECT_SIZE_LIMIT_BYTES, "release_task_snapshot_source_or_registry_changed", "default")
    if parent.resolve() != ROOT.resolve() or source.resolve() != (parent / f"RELEASE_RUN/candidate-{version}/source").resolve():
        return refused
    try:
        before = MANIFEST_PATH.read_bytes()
        manifest = json.loads(before)
        state = _git_repository_state()
        local = subprocess.run(["git", "-C", str(source), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "-C", str(source), "status", "--porcelain"], capture_output=True, text=True, check=True).stdout.strip()
        result = _release_task_budget_profile(parent)
        if (dirty or local != state.get("head") or state != _git_repository_state()
                or before != MANIFEST_PATH.read_bytes() or _prospective_epoch_writer_status()["active"]
                or _prospective_epoch_pending_reasons(manifest)):
            return refused
        return result
    except (OSError, ValueError, subprocess.SubprocessError):
        return refused


def register_release_task_scope() -> dict:
    """Register the one Owner-approved candidate root without creating it."""
    task_id, version, approval = _release_budget_spec()

    manifest, _raw, errors = _strict_registry_snapshot()
    if errors:
        return {"ok": False, "reasons": ["release_task_registry_invalid"]}
    epoch = manifest.get("prospective_epoch")
    if not isinstance(epoch, dict) or _epoch_verify_files(epoch, manifest=manifest):
        return {"ok": False, "reasons": ["release_task_epoch_invalid"]}
    budget = epoch.get("release_task_budget")
    scope = _task_scope_path(ROOT, task_id, version)
    state = _git_repository_state()
    if (
        not isinstance(budget, dict)
        or budget.get("task_id") != task_id
        or budget.get("limit_bytes") != _release_task_budget_limit(task_id)
        or budget.get("owner_approval") != approval
        or budget.get("scope_path") != str(scope)
        or budget.get("source_sha") != state.get("head")
        or epoch.get("source_sha") != state.get("head")
        or state.get("dirty")
        or (ROOT / "VERSION.txt").read_text(encoding="utf-8").strip() != version
    ):
        return {"ok": False, "reasons": ["release_task_budget_scope_or_source_mismatch"]}
    matches = []
    for entry in manifest.get("artifacts", []):
        if not isinstance(entry, dict):
            return {"ok": False, "reasons": ["release_task_registry_invalid"]}
        try:
            if _path_key(_entry_path(entry)) == _path_key(scope):
                matches.append(entry)
        except (KeyError, TypeError, ValueError, OSError):
            return {"ok": False, "reasons": ["release_task_registry_invalid"]}
    # A scope generation that was consumed with deletion proof stays terminal history; other release_task_scope generations (for example the recovery
    # generation, which has no deletion proof) are the only candidates for the ordinary non-deleted MISSING -> DISPOSABLE reactivation.
    live_matches = [e for e in matches if not (str(e.get("lifecycle") or "").upper() == "MISSING" and e.get("deletion_provenance"))
                    and str(e.get("kind") or "") == "release_task_scope"]
    if matches:
        if len(live_matches) == 1 and len([e for e in matches if e is not live_matches[0] and str(e.get("lifecycle") or "").upper() != "MISSING"]) == 0:
            entry = live_matches[0]
            provenance = entry.get("provenance") if isinstance(entry.get("provenance"), dict) else {}
            reactivatable = (
                str(entry.get("lifecycle") or "").upper() == "MISSING"
                and not os.path.lexists(scope)
                and _path_key(entry.get("path", "")) == _path_key(scope)
                and str(entry.get("kind") or "") == "release_task_scope"
                and str(entry.get("owner") or "") == task_id
                and str(entry.get("scope_id") or "") == task_id
                and str(entry.get("run_id") or "") == task_id
                and str(entry.get("scope_root") or "") == str(scope)
                and entry.get("bytes") == 0
                and not entry.get("deletion_provenance")
                and provenance.get("registered_by") == "cleanup_work_artifacts.py"
                and str(provenance.get("scope_id") or "") == task_id
                and str(provenance.get("run_id") or "") == task_id
                and str(provenance.get("scope_root") or "") == str(scope)
            )
            if reactivatable:
                set_artifact_status(str(entry.get("id") or task_id), "DISPOSABLE", lifecycle="DISPOSABLE")
                refreshed, _raw, refresh_errors = _strict_registry_snapshot()
                if refresh_errors:
                    return {"ok": False, "reasons": refresh_errors}
                limit, error, profile = _release_task_budget_profile_for_manifest(ROOT, refreshed, state)
                if error or profile != task_id or limit != _release_task_budget_limit(task_id):
                    return {"ok": False, "reasons": [error or "release_task_scope_reactivation_failed"]}
                return {
                    "ok": True,
                    "registered": False,
                    "reactivated": True,
                    "path": str(scope),
                    "lifecycle": "DISPOSABLE",
                }
        limit, error, profile = _release_task_budget_profile_for_manifest(ROOT, manifest, state)
        if error or profile != task_id:
            return {"ok": False, "reasons": [error or "release_task_scope_registration_conflict"]}
        return {"ok": True, "registered": False, "path": str(scope), "lifecycle": "DISPOSABLE"}
    register_artifact(
        artifact_id=task_id,
        path=scope,
        kind="release_task_scope",
        created_by="cleanup_work_artifacts.py",
        owner=task_id,
        purpose="Owner-authorized temporary 0.1.5 release acceptance scope",
        lifecycle="DISPOSABLE",
        scope_id=task_id,
        run_id=task_id,
        scope_root=scope,
        provenance={"source_sha": epoch.get("source_sha"), "epoch_id": epoch.get("epoch_id")},
    )
    return {"ok": True, "registered": True, "path": str(scope), "lifecycle": "DISPOSABLE"}


# Owner 2026-11-09: "Cho phép, kiểm nốt Setup đi, có lỗi thì sửa luôn rồi đưa t bản hoàn chỉnh để test."  Root narrowed this to ONE explicit recovery for the
# release-0.1.17 scope whose root was consumed by an approved disposal (the registry then refuses reactivation by design).
RELEASE_SCOPE_RECOVERY_AUTHORIZATION = "Cho phép, kiểm nốt Setup đi, có lỗi thì sửa luôn rồi đưa t bản hoàn chỉnh để test."


# Owner 2026-11-19: explicit one-shot recovery of the consumed release-0.1.24 scope, preserving all data/evidence; the same CAS/lineage route as 0.1.17.
RELEASE_SCOPE_RECOVERY_AUTHORIZATION_0124 = (
    "Owner 2026-11-19 authorized recovery of the consumed release-0.1.24 quota scope (one shot), preserving all data and evidence, "
    "to build the full Lesson image+text payload and the Dissonance payloads for both fonts."
)
RELEASE_SCOPE_RECOVERY_AUTHORIZATIONS = {
    RELEASE_TASK_0117_BUDGET_ID: RELEASE_SCOPE_RECOVERY_AUTHORIZATION,
    RELEASE_TASK_0124_BUDGET_ID: RELEASE_SCOPE_RECOVERY_AUTHORIZATION_0124,
}


def recover_release_task_scope(expected_manifest_sha256: str | None, owner_authorization: str | None) -> dict:
    """Create ONE new-generation budget scope entry for the same release task after its scope root was consumed.

    This is NOT automatic reactivation.  The old MISSING entry keeps its deletion proof byte for byte; a second entry (new unique id, same exact
    ``_task_scope_path``, zero bytes, DISPOSABLE) is added under a registry compare-and-swap, with lineage to the consumed entry.  It requires an explicit
    invocation tied to the Owner's authorization quote and to the registry hash the caller read, a clean HEAD that equals the active epoch/budget source,
    the exact version, no existing path, and at most one active scope at that path.
    """
    from work_paths import RegistryChanged, register_artifacts
    task_id, version, approval = _release_budget_spec()
    if task_id not in RELEASE_SCOPE_RECOVERY_AUTHORIZATIONS:
        return {"ok": False, "reasons": ["release_scope_recovery_wrong_task"]}
    recovery_quote = RELEASE_SCOPE_RECOVERY_AUTHORIZATIONS[task_id]
    if owner_authorization != recovery_quote:
        return {"ok": False, "reasons": ["release_scope_recovery_authorization_missing"]}
    digest = str(expected_manifest_sha256 or "").strip().lower()
    if len(digest) != 64:
        return {"ok": False, "reasons": ["release_scope_recovery_cas_missing"]}
    manifest, _raw, errors = _strict_registry_snapshot()
    if errors:
        return {"ok": False, "reasons": ["release_task_registry_invalid"]}
    if hashlib.sha256(MANIFEST_PATH.read_bytes()).hexdigest() != digest:
        return {"ok": False, "reasons": ["release_scope_recovery_cas_mismatch"]}
    epoch = manifest.get("prospective_epoch")
    if not isinstance(epoch, dict) or _epoch_verify_files(epoch, manifest=manifest):
        return {"ok": False, "reasons": ["release_task_epoch_invalid"]}
    budget = epoch.get("release_task_budget")
    scope = _task_scope_path(ROOT, task_id, version)
    state = _git_repository_state()
    if (
        not isinstance(budget, dict)
        or budget.get("task_id") != task_id
        or budget.get("limit_bytes") != _release_task_budget_limit(task_id)
        or budget.get("owner_approval") != approval
        or budget.get("scope_path") != str(scope)
        or budget.get("source_sha") != state.get("head")
        or epoch.get("source_sha") != state.get("head")
        or state.get("dirty")
        or (ROOT / "VERSION.txt").read_text(encoding="utf-8").strip() != version
    ):
        return {"ok": False, "reasons": ["release_task_budget_scope_or_source_mismatch"]}
    if os.path.lexists(scope):
        return {"ok": False, "reasons": ["release_scope_recovery_scope_path_exists"]}
    consumed = []
    for entry in manifest.get("artifacts", []):
        if not isinstance(entry, dict):
            return {"ok": False, "reasons": ["release_task_registry_invalid"]}
        try:
            at_scope = _path_key(_entry_path(entry)) == _path_key(scope)
        except (KeyError, TypeError, ValueError, OSError):
            return {"ok": False, "reasons": ["release_task_registry_invalid"]}
        if str(entry.get("id") or "").startswith(task_id + ":recovery:") and str(entry.get("lifecycle") or "").upper() != "MISSING":
            return {"ok": False, "reasons": ["release_scope_recovery_already_active"]}
        if not at_scope:
            continue
        if str(entry.get("lifecycle") or "").upper() != "MISSING":
            return {"ok": False, "reasons": ["release_scope_recovery_active_scope_exists"]}
        if str(entry.get("id") or "") == task_id and str(entry.get("kind") or "") == "release_task_scope":
            consumed.append(entry)          # other MISSING records at the path (the disposal's own run record) are harmless history
    if len(consumed) != 1:
        return {"ok": False, "reasons": ["release_scope_recovery_consumed_entry_not_unique"]}
    old = consumed[0]
    proof = old.get("deletion_provenance")
    if (
        str(old.get("id") or "") != task_id
        or str(old.get("kind") or "") != "release_task_scope"
        or str(old.get("owner") or "") != task_id
        or str(old.get("scope_id") or "") != task_id
        or str(old.get("run_id") or "") != task_id
        or str(old.get("scope_root") or "") != str(scope)
        or old.get("bytes") != 0
        or not isinstance(proof, dict)
        or proof.get("result") != "deleted"
        or _path_key(proof.get("path", "")) != _path_key(scope)
    ):
        return {"ok": False, "reasons": ["release_scope_recovery_consumed_entry_not_exact"]}
    old_sha = hashlib.sha256(json.dumps(old, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
    new_id = f"{task_id}:recovery:{old_sha[:12]}"
    if any(str(entry.get("id") or "") == new_id for entry in manifest.get("artifacts", [])):
        return {"ok": False, "reasons": ["release_scope_recovery_replay"]}
    try:
        register_artifacts(
            [{
                "artifact_id": new_id,
                "path": scope,
                "kind": "release_task_scope",
                "created_by": "cleanup_work_artifacts.py",
                "owner": task_id,
                "purpose": "Owner-authorized release scope recovery: new generation after the consumed scope root (lineage in provenance)",
                "lifecycle": "DISPOSABLE",
                "scope_id": task_id,
                "run_id": task_id,
                "scope_root": scope,
                "size_bytes": 0,
                "provenance": {
                    "source_sha": epoch.get("source_sha"), "epoch_id": epoch.get("epoch_id"),
                    "recovery_of": task_id, "consumed_entry_sha256": old_sha, "consumed_deleted_at": proof.get("deleted_at"),
                    "consumed_scope_id": proof.get("scope_id"), "manifest_sha256_before": digest,
                    "owner_authorization_sha256": hashlib.sha256(recovery_quote.encode("utf-8")).hexdigest(),
                },
            }],
            expected_manifest_sha256=digest,
        )
    except RegistryChanged:
        return {"ok": False, "reasons": ["release_scope_recovery_cas_mismatch"]}
    refreshed, _raw, refresh_errors = _strict_registry_snapshot()
    if refresh_errors:
        return {"ok": False, "reasons": refresh_errors}
    limit, error, profile = _release_task_budget_profile_for_manifest(ROOT, refreshed, state)
    if error or profile != task_id or limit != _release_task_budget_limit(task_id):
        return {"ok": False, "reasons": [error or "release_scope_recovery_profile_not_restored"]}
    return {"ok": True, "recovered": True, "new_entry_id": new_id, "consumed_entry_sha256": old_sha, "path": str(scope), "limit_bytes": limit, "profile": profile}


def _release_task_budget_profile_for_manifest(root: Path, manifest: dict, state: dict) -> tuple[int, str | None, str]:
    """Internal profile resolver when a strict manifest and Git state are already read."""
    task_id, version, approval = _release_budget_spec()

    expected_scope = _task_scope_path(root, task_id, version)
    epoch = manifest.get("prospective_epoch")
    budget = epoch.get("release_task_budget") if isinstance(epoch, dict) else None
    if not isinstance(budget, dict):
        return PROJECT_SIZE_LIMIT_BYTES, "release_task_budget_missing", "default"
    if (
        budget.get("task_id") != task_id
        or budget.get("limit_bytes") != _release_task_budget_limit(task_id)
        or budget.get("owner_approval") != approval
        or budget.get("scope_path") != str(expected_scope)
        or budget.get("source_sha") != epoch.get("source_sha")
        or state.get("head") != epoch.get("source_sha")
        or state.get("dirty")
    ):
        return PROJECT_SIZE_LIMIT_BYTES, "release_task_budget_scope_or_source_mismatch", "default"
    scope_records = []
    for item in manifest.get("artifacts", []):
        if not isinstance(item, dict):
            return PROJECT_SIZE_LIMIT_BYTES, "release_task_registry_invalid", "default"
        try:
            item_path = _entry_path(item)
        except (KeyError, TypeError, ValueError, OSError):
            return PROJECT_SIZE_LIMIT_BYTES, "release_task_registry_invalid", "default"
        if _path_key(item_path) == _path_key(expected_scope) and str(item.get("lifecycle") or "").upper() != "MISSING":
            scope_records.append(item)
    if not scope_records:
        return PROJECT_SIZE_LIMIT_BYTES, None, "terminal-default"
    if len(scope_records) != 1:
        return PROJECT_SIZE_LIMIT_BYTES, "release_task_scope_ambiguous", "default"
    entry = scope_records[0]
    if str(entry.get("lifecycle") or "").upper() == "MISSING" and not os.path.lexists(expected_scope):
        return PROJECT_SIZE_LIMIT_BYTES, None, "terminal-default"
    if (
        str(entry.get("lifecycle") or "").upper() != "DISPOSABLE"
        or str(entry.get("owner") or "") != task_id
        or str(entry.get("kind") or "") != "release_task_scope"
        or str(entry.get("scope_id") or "") != task_id
        or str(entry.get("run_id") or "") != task_id
        or str(entry.get("scope_root") or "") != str(expected_scope)
    ):
        return PROJECT_SIZE_LIMIT_BYTES, "release_task_scope_not_registered_exactly", "default"
    return _release_task_budget_limit(task_id), None, task_id


def _project_size_snapshot(*, timeout_seconds: float = DEFAULT_INVENTORY_TIMEOUT_SECONDS,
                           max_items: int = DEFAULT_INVENTORY_MAX_ITEMS,
                           approved_game_copy: Path | None = None) -> dict:
    """Measure regular files only; links, special nodes and scan errors fail closed."""

    root = _project_inventory_root()
    project_limit, profile_error, profile = _release_task_budget_profile(root)
    budget = InventoryBudget(timeout_seconds=timeout_seconds, max_items=max_items)
    copy_relative = "TEST_RUN/renpy-complete/game-copy"
    copy_limit = 1288490188  # Owner approval 2026-10-10; exact temporary root only.
    copy_exemption = None
    if approved_game_copy is not None:
        expected = root / copy_relative
        if _path_key(approved_game_copy) != _path_key(expected):
            raise ValueError("temporary copy exemption only permits TEST_RUN/renpy-complete/game-copy")
        manifest, _raw, registry_errors = _strict_registry_snapshot()
        owned = any(_path_key(entry.get("path", "")) == _path_key(expected)
                    and entry.get("kind") == "test_game_copy"
                    and entry.get("owner") == "renpy-complete"
                    and entry.get("lifecycle") == "DISPOSABLE"
                    for entry in manifest.get("artifacts", []) if isinstance(entry, dict))
        if registry_errors or not owned:
            raise ValueError("temporary copy exemption requires exact registered disposable renpy-complete owner")
        copy_exemption = copy_relative
    exclusions = {
        _path_key(root / relative.replace("/", os.sep)): (relative, reason)
        for relative, reason in PROJECT_SIZE_EXEMPTIONS.items()
    }
    if copy_exemption: exclusions[_path_key(root / copy_relative)] = (copy_relative, "Owner-approved one temporary RenPy copy; 1.2 GiB cap")
    exempt_bytes = {relative: 0 for relative in PROJECT_SIZE_EXEMPTIONS}
    if copy_exemption: exempt_bytes[copy_relative] = 0
    project_bytes = 0
    stack = [(root, None)]
    errors: list[dict] = []
    while stack and not budget.failure:
        directory, inherited_exemption = stack.pop()
        try:
            with os.scandir(_filesystem_path(directory)) as children:
                for child in children:
                    path = directory / child.name
                    try:
                        budget.check(path)
                        info = child.stat(follow_symlinks=False)
                        attrs = int(getattr(info, "st_file_attributes", 0))
                        is_reparse = bool(attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
                        if stat.S_ISLNK(info.st_mode) or is_reparse:
                            errors.append({"path": str(path), "error": "link_or_reparse_point"})
                            continue
                        key = _path_key(path)
                        exemption = inherited_exemption or exclusions.get(key)
                        if stat.S_ISDIR(info.st_mode):
                            stack.append((path, exemption))
                            continue
                        if not stat.S_ISREG(info.st_mode):
                            errors.append({"path": str(path), "error": "unsupported_special_file"})
                            continue
                        size = int(info.st_size)
                        if exemption:
                            exempt_bytes[exemption[0]] += size
                        else:
                            project_bytes += size
                    except InventoryFailure as exc:
                        errors.append({
                            "path": str(exc.details.get("path") or path),
                            "error": str(exc.details.get("reason") or exc),
                        })
                        break
                    except OSError as exc:
                        errors.append({"path": str(path), "error": f"{type(exc).__name__}: {exc}"})
        except (InventoryFailure, OSError) as exc:
            details = getattr(exc, "details", {})
            errors.append({
                "path": str(details.get("path") or directory),
                "error": str(details.get("reason") or exc),
            })
    if profile_error:
        errors.append({"path": str(root / "TEST_RUN" / "artifacts_manifest.json"), "error": profile_error})
    complete = not errors and budget.failure is None
    exemptions = []
    for relative, reason in PROJECT_SIZE_EXEMPTIONS.items():
        exempt_root = root / relative.replace("/", os.sep)
        if exempt_bytes[relative] or os.path.lexists(exempt_root):
            exemptions.append({"path": relative, "bytes": exempt_bytes[relative], "reason": reason})
    copy_bytes = exempt_bytes.get(copy_relative, 0)
    if copy_exemption:
        exemptions.append({"path": copy_relative, "bytes": copy_bytes, "limit_bytes": copy_limit,
                           "reason": "Owner approval 2026-10-10, one registered disposable copy only"})
    shared_bytes = sum(exempt_bytes[relative] for relative in PROJECT_SIZE_EXEMPTIONS)
    result = {
        "root": str(root),
        "approved_game_copy_bytes": copy_bytes,
        "approved_game_copy_limit_bytes": copy_limit if copy_exemption else 0,
        "non_exempt_bytes": project_bytes if complete else None,
        "limit_bytes": project_limit,
        "budget_profile": profile,
        "exempt_bytes": shared_bytes if complete else None,
        "exempt_limit_bytes": PROJECT_EXEMPT_SIZE_LIMIT_BYTES,
        "within_limit": complete and project_bytes <= project_limit and shared_bytes <= PROJECT_EXEMPT_SIZE_LIMIT_BYTES and (not copy_exemption or copy_bytes <= copy_limit),
        "complete": complete,
        "exemptions": exemptions,
        "inventory": budget.report(),
        "errors": errors[:REPORT_INLINE_RECORD_LIMIT],
    }
    diagnostic_path = str(os.environ.get("VNTEXT_RELEASE_QUOTA_DIAGNOSTIC") or "").strip()
    if diagnostic_path:
        target = Path(diagnostic_path)
        artifact_id = str(os.environ.get("VNTEXT_RELEASE_QUOTA_DIAGNOSTIC_ARTIFACT_ID") or "").strip()
        scope = ambient_scope()
        try:
            resolved = assert_artifact_under_work(target, "release quota diagnostic")
            info = target.lstat() if os.path.lexists(target) else None
            attributes = int(getattr(info, "st_file_attributes", 0)) if info else 0
            is_link = bool(info and (stat.S_ISLNK(info.st_mode) or attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)))
            manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
            registered = next((item for item in manifest.get("artifacts", []) if item.get("id") == artifact_id), None)
            if (
                artifact_id
                and resolved == target.resolve()
                and target.parent.is_dir()
                and not is_link
                and (info is None or stat.S_ISREG(info.st_mode))
                and registered
                and Path(registered.get("path", "")).resolve() == resolved
                and registered.get("owner") == "test_renpy_native_sdk.py"
                and registered.get("lifecycle") == "DISPOSABLE"
                and registered.get("scope_id") == scope["scope_id"]
                and registered.get("run_id") == scope["run_id"]
            ):
                target.write_text(json.dumps(result, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
        except (OSError, RuntimeError, ValueError, TypeError, json.JSONDecodeError):
            pass
    return result


def _migration_source_sha() -> str:
    configured = str(os.environ.get("VNTEXT_SOURCE_SHA") or "").strip()
    if configured:
        return configured
    try:
        return subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unavailable"


def _migration_default_field(value: object, *, field: str) -> bool:
    text = str(value or "").strip().casefold()
    if not text:
        return True
    if field == "owner":
        return text in {"unknown", "legacy", "cleanup_work_artifacts.py"} or text.startswith("legacy:")
    return (
        text in {"unknown", "legacy", "manual review required"}
        or "unclassified" in text
        or "manual review" in text
        or "legacy artifact" in text
    )


def _migration_preference(entry: dict) -> tuple[int, str, str]:
    default_fields = int(_migration_default_field(entry.get("owner"), field="owner"))
    default_fields += int(_migration_default_field(entry.get("purpose"), field="purpose"))
    # ISO timestamps sort oldest-first; missing metadata is least preferred.
    created = str(entry.get("created_at") or "9999-12-31T23:59:59Z")
    return default_fields, created, str(entry.get("id") or "")


def _archive_record(
    entry: dict,
    *,
    reason: str,
    source_sha: str,
    source_schema: object,
) -> dict:
    record = dict(entry)
    record.update(
        {
            "archive_id": f"{entry.get('id')}:{reason}",
            "archived_at": utc_now(),
            "archive_reason": reason,
            "migration_source_sha": source_sha,
            "migration_source_schema": source_schema,
            "lifecycle_before_archive": str(entry.get("lifecycle") or "UNKNOWN"),
            "status_before_archive": str(entry.get("status") or "ACTIVE"),
        }
    )
    return record


def migrate_registry(*, dry_run: bool = True, source_sha: str | None = None) -> dict:
    """Archive terminal/duplicate registry metadata without deleting files.

    MISSING/STALE entries are historical terminal records. UNKNOWN entries are
    only deduplicated when the same physical path has multiple registrations;
    a lone UNKNOWN remains live and unresolved.
    """

    from work_paths import _load_manifest, _save_manifest

    manifest = _load_manifest()
    artifacts = [dict(item) for item in manifest.get("artifacts", []) if isinstance(item, dict)]
    archive = [dict(item) for item in manifest.get("archive", []) if isinstance(item, dict)]
    source = str(source_sha or _migration_source_sha())
    source_schema = manifest.get("schema_version", manifest.get("version", "unknown"))
    existing_archive_keys = {
        (str(item.get("id") or ""), str(item.get("archive_reason") or ""))
        for item in archive
    }
    plans: list[dict] = []

    for entry in artifacts:
        lifecycle = str(entry.get("lifecycle") or entry.get("status") or "UNKNOWN").upper()
        if lifecycle in {"MISSING", "STALE"}:
            reason = f"historical_{lifecycle.casefold()}"
            plans.append(
                {
                    "entry": entry,
                    "reason": reason,
                    "archive_key": (str(entry.get("id") or ""), reason),
                }
            )

    unknown_by_path: dict[str, list[dict]] = {}
    for entry in artifacts:
        lifecycle = str(entry.get("lifecycle") or entry.get("status") or "UNKNOWN").upper()
        if lifecycle != "UNKNOWN":
            continue
        try:
            path = _entry_path(entry)
        except (KeyError, TypeError, ValueError, OSError):
            continue
        if not path.exists():
            continue
        unknown_by_path.setdefault(_path_key(path), []).append(entry)
    for path_key, entries in unknown_by_path.items():
        if len(entries) < 2:
            continue
        canonical = sorted(entries, key=_migration_preference)[0]
        for entry in entries:
            if str(entry.get("id")) == str(canonical.get("id")):
                continue
            plans.append(
                {
                    "entry": entry,
                    "reason": "duplicate_unknown_registration",
                    "canonical_id": canonical.get("id"),
                    "path_key": path_key,
                    "archive_key": (str(entry.get("id") or ""), "duplicate_unknown_registration"),
                }
            )

    planned_ids = {str(item["entry"].get("id") or "") for item in plans}
    simulated = [item for item in artifacts if str(item.get("id") or "") not in planned_ids]
    active_counts: dict[str, int] = {}
    for item in artifacts:
        state = str(item.get("lifecycle") or item.get("status") or "UNKNOWN").upper()
        active_counts[state] = active_counts.get(state, 0) + 1
    simulated_counts: dict[str, int] = {}
    for item in simulated:
        state = str(item.get("lifecycle") or item.get("status") or "UNKNOWN").upper()
        simulated_counts[state] = simulated_counts.get(state, 0) + 1

    archive_counts: dict[str, int] = {}
    planned_records = []
    for plan in plans:
        entry = plan["entry"]
        reason = str(plan["reason"])
        archive_counts[reason] = archive_counts.get(reason, 0) + 1
        planned_records.append(
            {
                "id": entry.get("id"),
                "path": entry.get("path"),
                "reason": reason,
                "canonical_id": plan.get("canonical_id"),
                "already_archived": plan["archive_key"] in existing_archive_keys,
            }
        )
    physical = {"existing": 0, "missing": 0, "invalid": 0}
    for entry in artifacts:
        try:
            physical["existing" if _entry_path(entry).exists() else "missing"] += 1
        except (KeyError, TypeError, ValueError, OSError):
            physical["invalid"] += 1
    live_unresolved = {
        state: count
        for state, count in simulated_counts.items()
        if state in {"UNKNOWN", "MISSING", "STALE"} and count
    }
    applied = not dry_run
    if applied and plans:
        for plan in plans:
            if plan["archive_key"] not in existing_archive_keys:
                archive.append(
                    _archive_record(
                        plan["entry"],
                        reason=str(plan["reason"]),
                        source_sha=source,
                        source_schema=source_schema,
                    )
                )
        manifest["artifacts"] = [item for item in artifacts if str(item.get("id") or "") not in planned_ids]
        manifest["archive"] = archive
        _save_manifest(manifest)

    return {
        "schema_version": 1,
        "utc": utc_now(),
        "dry_run": bool(dry_run),
        "applied": applied,
        "manifest_path": str(MANIFEST_PATH),
        "migration_source_sha": source,
        "migration_source_schema": source_schema,
        "planned_archive_count": len(plans),
        "planned_archive_records": planned_records,
        "archive_counts_by_reason": archive_counts,
        "existing_archive_count": len(archive),
        "active_counts_before": active_counts,
        "active_counts_after": simulated_counts,
        "live_unresolved": live_unresolved,
        "physical_inventory": physical,
        "ok": not bool(live_unresolved),
        "status": "PASS" if not live_unresolved else "REVIEW_REQUIRED",
    }


def _prospective_epoch_root() -> Path:
    return WORK_ROOT / "artifact-registry-epochs"


def _prospective_epoch_incident_path() -> Path:
    return WORK_ROOT / INCIDENT_SCOPE_ID / "artifacts_manifest.before-recovery.json"


# Transaction-scoped integrity memo.  Verifying the epoch chain re-hashes and re-parses the same immutable rollback snapshots once per link
# and again for every recursion (~880 hashes / ~1300 parses of 26 MB manifests for one cleanup call).  A result is reused only while a
# transaction wrapper is active (depth > 0; the outermost one clears the memo on entry and exit, nested ones leave it alone), only for files
# under the immutable epoch-snapshot directory, and only while the file identity (size, mtime_ns, ctime_ns, file id, volume) is unchanged.
# A replacement file gets a new file id; the one thing identity cannot see is an in-place rewrite that keeps size and mtime and does not
# change the file id, which is outside this tool's threat model (snapshots are written once, atomically, and never edited).  Direct calls
# outside a transaction and the live registry are never memoised.  Cached JSON objects are read-only by contract.
_INTEGRITY_CACHE: dict = {}
_TXN_DEPTH = 0
INTEGRITY_STATS = {"hash_misses": 0, "json_misses": 0, "hits": 0}


def _clear_integrity_cache() -> None:
    _INTEGRITY_CACHE.clear()
    globals()["_JSON_MEMO_BYTES"] = 0


def _file_signature(path: Path):
    try:
        info = path.stat()
    except OSError:
        return None
    return (str(path), info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_ino, info.st_dev)


def _memo_allowed(path: Path) -> bool:
    if _TXN_DEPTH <= 0:
        return False
    try:
        resolved = Path(path).resolve()
        return _prospective_epoch_root().resolve() in resolved.parents and resolved != MANIFEST_PATH.resolve()
    except OSError:
        return False


def _sha256_file(path: Path) -> str:
    signature = _file_signature(path) if _memo_allowed(path) else None
    if signature is not None:
        cached = _INTEGRITY_CACHE.get(("sha", signature))
        if cached is not None:
            INTEGRITY_STATS["hits"] += 1
            return cached
    INTEGRITY_STATS["hash_misses"] += 1
    digest = hashlib.sha256()
    # Epoch hashes authenticate logical bytes across lossless storage migration.
    if _prospective_epoch_root().resolve() in Path(path).resolve().parents:
        digest.update(snapshot_bytes(Path(path)))
        result = digest.hexdigest().upper()
        if signature is not None and signature == _file_signature(path):
            _INTEGRITY_CACHE[("sha", signature)] = result
        return result
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    result = digest.hexdigest().upper()
    if signature is not None and signature == _file_signature(path):
        _INTEGRITY_CACHE[("sha", signature)] = result
    return result


# Memory bound for the integrity memo.  Every epoch keeps a ~50 MB copy of the registry (rollback_manifest.json); caching 140+ fully parsed copies held 4.5 GB on an 8 GB
# machine and thrashed the end-of-publish inventory (inventory_timeout).  Large documents are therefore never cached whole: the epoch chain asks for a PROJECTION of
# the only fields it verifies, and any unprojected document above the bound is parsed on demand and released.
JSON_MEMO_MAX_SOURCE_BYTES = 4 * 1024 * 1024
JSON_MEMO_MAX_TOTAL_BYTES = 64 * 1024 * 1024
EPOCH_RECORD_PREFIX = "artifact-registry-epoch:"
_JSON_MEMO_BYTES = 0


from registry_storage import project_epoch_chain_manifest as _project_epoch_chain_manifest


def _read_json_cached(path: Path, project=None):
    """Parse an immutable snapshot once per transaction; raises like ``json.loads(path.read_text())`` (callers must not mutate the result).
    ``project`` reduces a large document to the fields the caller verifies BEFORE it is cached; memo memory stays bounded."""

    global _JSON_MEMO_BYTES
    path = Path(path)
    signature = _file_signature(path) if _memo_allowed(path) else None
    key = ("json", signature, getattr(project, "__name__", ""))
    if signature is not None and key in _INTEGRITY_CACHE:
        INTEGRITY_STATS["hits"] += 1
        return _INTEGRITY_CACHE[key]
    document = snapshot_json(path)
    INTEGRITY_STATS["json_misses"] += 1
    if project is not None:
        document = project(document)
    if signature is not None and signature == _file_signature(path):
        size = int(signature[1]) if isinstance(signature, tuple) and len(signature) > 1 and isinstance(signature[1], int) else 0
        # A projection is charged for its REAL size (serialised length), never an assumed small one; an unexpectedly large projection simply stops being memoised once the budget is used.
        retained = len(json.dumps(document, separators=(",", ":"), default=str))
        if (project is not None or max(size, retained) <= JSON_MEMO_MAX_SOURCE_BYTES) and _JSON_MEMO_BYTES + retained <= JSON_MEMO_MAX_TOTAL_BYTES:
            _INTEGRITY_CACHE[key] = document
            _JSON_MEMO_BYTES += retained
    return document


def _git_repository_state() -> dict:
    try:
        head = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL, timeout=10,
        ).strip()
        dirty = subprocess.check_output(
            ["git", "status", "--porcelain=v1"], cwd=ROOT, text=True, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL, timeout=10,
        ).strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return {"head": "", "dirty": True, "error": str(exc)}
    return {"head": head, "dirty": bool(dirty), "error": ""}


def _git_is_ancestor(ancestor: str, descendant: str) -> bool:
    if not ancestor or not descendant or ancestor == descendant:
        return False
    try:
        result = subprocess.run(
            ["git", "merge-base", "--is-ancestor", ancestor, descendant],
            cwd=ROOT,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def _git_version_at(revision: str) -> str | None:
    if not revision:
        return None
    try:
        result = subprocess.run(
            ["git", "show", f"{revision}:VERSION.txt"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def _prospective_epoch_writer_status() -> dict:
    lock = WORK_ROOT / ".artifact-registry-epoch.writer.lock"
    marker = str(os.environ.get("VNTEXT_ARTIFACT_REGISTRY_WRITER") or "").strip()
    return {
        "active": bool(marker or lock.exists()),
        "marker": marker,
        "lock_path": str(lock),
    }


def _valid_epoch_id(epoch_id: str) -> bool:
    return bool(epoch_id) and all(ch.isalnum() or ch in "-_" for ch in epoch_id) and len(epoch_id) <= 96


def _valid_git_sha(value: str) -> bool:
    return len(value) == 40 and all(character in "0123456789abcdefABCDEF" for character in value)


def _incident_identity() -> dict:
    path = _prospective_epoch_incident_path()
    if not os.path.lexists(path):
        return {"scope_id": INCIDENT_SCOPE_ID, "path": str(path), "status": "MISSING"}
    try:
        info = path.lstat()
        attributes = int(getattr(info, "st_file_attributes", 0))
        is_reparse = bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
        if stat.S_ISLNK(info.st_mode) or is_reparse or not stat.S_ISREG(info.st_mode):
            return {"scope_id": INCIDENT_SCOPE_ID, "path": str(path), "status": "INVALID", "error": "incident_not_regular_file"}
        document = json.loads(path.read_text(encoding="utf-8"))
        count = len(document.get("artifacts") or [])
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, AttributeError, TypeError) as exc:
        return {"scope_id": INCIDENT_SCOPE_ID, "path": str(path), "status": "INVALID", "error": str(exc)}
    actual = _sha256_file(path)
    return {
        "scope_id": INCIDENT_SCOPE_ID,
        "path": str(path),
        "sha256": actual,
        "artifact_count": count,
        "expected_sha256": INCIDENT_REGISTRY_SHA256,
        "expected_artifact_count": INCIDENT_REGISTRY_COUNT,
        "status": "PASS" if actual == INCIDENT_REGISTRY_SHA256 and count == INCIDENT_REGISTRY_COUNT else "FAIL",
    }


def _epoch_scope_boundary() -> dict:
    return {
        "root": str(_absolute_path(WORK_ROOT)),
        "allowed_roots": [str(_absolute_path(WORK_ROOT))],
        "external_game_data": "excluded",
        "user_data": "excluded",
        "deletion": "forbidden",
    }


def _registered_epoch_scope(child: Path, manifest: dict) -> bool:
    artifact_records = manifest.get("artifacts")
    if not isinstance(artifact_records, list):
        return False
    for entry in artifact_records:
        if not isinstance(entry, dict):
            continue
        if (
            entry.get("id") != f"artifact-registry-epoch:{child.name}:scope"
            or entry.get("kind") != "artifact_registry_epoch"
            or entry.get("owner") != "artifact_registry_epoch"
            or entry.get("lifecycle") != "RETAINED"
            or entry.get("scope_id") != child.name
            or entry.get("run_id") != child.name
        ):
            continue
        try:
            if _path_key(_entry_path(entry)) == _path_key(child):
                return True
        except (KeyError, TypeError, ValueError, OSError):
            continue
    return False


def _prospective_epoch_pending_reasons(manifest: dict, *, allow_pending_scope: Path | None = None) -> list[str]:
    """Detect interrupted or unregistered epoch transactions without writing."""

    root = _prospective_epoch_root()
    if not root.exists():
        return []
    if not root.is_dir():
        return ["prospective_epoch_root_not_directory"]
    active = manifest.get("prospective_epoch")
    active_id = str(active.get("epoch_id")) if isinstance(active, dict) else ""
    allowed = allow_pending_scope.resolve() if allow_pending_scope is not None else None
    reasons = []
    try:
        children = list(root.iterdir())
    except OSError as exc:
        return [f"prospective_epoch_root_unreadable:{type(exc).__name__}"]
    for child in children:
        if not child.is_dir() or child.is_symlink():
            reasons.append(f"unregistered_epoch_path:{child.name}")
            continue
        registered_previous = _registered_epoch_scope(child, manifest)
        if child.name != active_id and not registered_previous:
            reasons.append(f"unregistered_epoch_scope:{child.name}")
            continue
        if (child / ".pending.json").exists() and child.resolve() != allowed:
            reasons.append("prospective_epoch_transaction_pending")
    return reasons


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    """Replace a control-plane file without exposing a truncated manifest."""

    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    finally:
        try:
            temp_path.unlink()
        except FileNotFoundError:
            pass


def _restore_manifest(raw_manifest: bytes | None) -> None:
    if raw_manifest is None:
        try:
            MANIFEST_PATH.unlink()
        except FileNotFoundError:
            pass
        return
    if not MANIFEST_PATH.is_file() or MANIFEST_PATH.read_bytes() != raw_manifest:
        _atomic_write_bytes(MANIFEST_PATH, raw_manifest)


def _remove_new_epoch_scope(scope: Path) -> None:
    root = _prospective_epoch_root().resolve()
    candidate = scope.resolve()
    if candidate.parent != root or candidate == root or candidate.is_symlink():
        raise RuntimeError(f"refusing transaction cleanup outside new epoch scope: {candidate}")
    if candidate.exists():
        shutil.rmtree(candidate)


def _epoch_acceptance_conditions() -> list[str]:
    return [
        "rollback snapshot exists and hash matches before canonical mutation",
        "the preserved incident matches its identity, an authorized empty-state reset is recorded, or an explicit fresh-public-clone declaration records absent private history",
        "source SHA and clean tree are verified with no active registry writer",
        "bounded current inventory is complete and not budget-limited",
        "known items retain evidence-backed lifecycle; unproven items remain UNKNOWN",
        "apply performs no artifact deletion and rerun is idempotent",
        "historical registry identity remains NOT_RECOVERABLE/UNVERIFIABLE",
    ]


def _epoch_provenance(
    *, epoch_id: str, source_sha: str, effective_at: str,
    reset_provenance: dict | None = None,
    fresh_public_clone_provenance: dict | None = None,
    release_task_id: str | None = None,
) -> dict:
    provenance = {
        "policy_version": PROSPECTIVE_EPOCH_POLICY_VERSION,
        "schema_version": PROSPECTIVE_EPOCH_SCHEMA_VERSION,
        "epoch_id": epoch_id,
        "effective_at": effective_at,
        "source_sha": source_sha,
        "manifest_schema": {"version": 2, "schema_version": 2},
        "scope_boundary": _epoch_scope_boundary(),
        "original_incident_identity": _incident_identity(),
        "audit_identity": {
            "actor": "Codex",
            "component": "tests/tools/cleanup_work_artifacts.py",
            "audit_id": f"artifact-registry-audit:{epoch_id}",
        },
        "acceptance_conditions": _epoch_acceptance_conditions(),
        "historical_hygiene": "NOT_RECOVERABLE/UNVERIFIABLE",
        "historical_registry_identity": {
            "artifact_count": HISTORICAL_REGISTRY_COUNT,
            "sha256": HISTORICAL_REGISTRY_SHA256,
            "status": "NOT_RECOVERABLE/UNVERIFIABLE",
        },
        "no_deletion": True,
    }
    if reset_provenance is not None:
        provenance["reset_provenance"] = dict(reset_provenance)
    if fresh_public_clone_provenance is not None:
        provenance["fresh_public_clone_provenance"] = dict(fresh_public_clone_provenance)
        provenance["historical_hygiene"] = "UNKNOWN"
    if release_task_id is not None:
        task_id, version, approval = _release_budget_spec(release_task_id)
        provenance["release_task_budget"] = {
            "task_id": task_id,
            "limit_bytes": _release_task_budget_limit(task_id),
            "scope_path": str(_task_scope_path(ROOT, task_id, version)),
            "source_sha": source_sha,
            "owner_approval": approval,
            "terminal_limit_bytes": PROJECT_SIZE_LIMIT_BYTES,
            "lifecycle": "active only while the exact registered candidate scope is DISPOSABLE",
        }
    return provenance


def _epoch_manifest_shape(manifest: dict) -> list[str]:
    failures = []
    if manifest.get("version") != 2 or manifest.get("schema_version") != 2:
        failures.append("manifest_schema_must_be_2")
    if not isinstance(manifest.get("artifacts"), list) or not isinstance(manifest.get("archive", []), list):
        failures.append("manifest_artifacts_and_archive_must_be_lists")
    return failures


def _strict_registry_snapshot() -> tuple[dict, bytes | None, list[str]]:
    """Read the registry strictly and retain exact bytes for rollback checks."""

    if not os.path.lexists(MANIFEST_PATH):
        return {
            "version": 2,
            "schema_version": 2,
            "artifacts": [],
        }, None, []
    try:
        info = MANIFEST_PATH.lstat()
        attributes = int(getattr(info, "st_file_attributes", 0))
        is_reparse = bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
        if stat.S_ISLNK(info.st_mode) or is_reparse or not stat.S_ISREG(info.st_mode):
            return {}, None, ["registry_manifest_not_regular_file"]
        raw = MANIFEST_PATH.read_bytes()
        manifest = json.loads(raw.decode("utf-8"))
        if not isinstance(manifest, dict):
            return {}, raw, ["registry_manifest_invalid"]
        verify_cold(manifest, MANIFEST_PATH)
        return manifest, raw, []
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError, KeyError):
        return {}, None, ["registry_manifest_invalid"]


def _classify_prospective_inventory(inventory: dict, reconciled: dict) -> list[dict]:
    entries = [item for item in reconciled.get("entries", []) if isinstance(item, dict)]
    index = _PathEntryIndex(entries)
    output = []
    for relative in sorted(inventory.get("items", {})):
        item = dict(inventory["items"][relative])
        path = _absolute_path(Path(str(item["path"])))
        matched = index.scoped_entry(path, allow_disposable_parent=True)
        if matched is not None:
            lifecycle = str(matched.get("lifecycle") or "UNKNOWN").upper()
            source = "registered"
            owner = str(matched.get("owner") or "unknown")
            purpose = str(matched.get("purpose") or "unclassified artifact; manual review required")
            artifact_id = matched.get("id")
            provenance = matched.get("provenance") if isinstance(matched.get("provenance"), dict) else None
        elif path == _absolute_path(E2E_GAME_COPY) or _path_is_under(path, E2E_GAME_COPY):
            lifecycle, source, owner, purpose = "PROTECTED", "protected_scope_rule", "cleanup_work_artifacts.py", "canonical game fixture"
            artifact_id, provenance = f"inventory:{relative}", None
        elif path == _absolute_path(MANIFEST_PATH) or _is_explicit_keep(path) or (
            path.name == REGISTRY_LOCK_GUARD_NAME and item.get("kind") == "file" and int(item.get("bytes") or 0) == 0
        ):
            lifecycle, source, owner, purpose = "RETAINED", "scope_rule", "cleanup_work_artifacts.py", "retained control-plane or evidence path"
            artifact_id, provenance = f"inventory:{relative}", None
        else:
            lifecycle, source, owner, purpose = "UNKNOWN", "unregistered_inventory", "unknown", "unregistered current artifact; manual review required"
            artifact_id, provenance = f"unknown:{relative}", None
        record = {
            "id": artifact_id,
            "path": str(path),
            "relative_path": relative,
            "kind": item.get("kind"),
            "bytes": int(item.get("bytes") or 0),
            "lifecycle": lifecycle,
            "status": "ACTIVE" if lifecycle in ACTIVE_LIFECYCLE_STATES else lifecycle,
            "classification_source": source,
            "owner": owner,
            "purpose": purpose,
        }
        if provenance is not None:
            record["provenance"] = provenance
        output.append(record)
    return output


def _epoch_verify_files(
    epoch: dict,
    *,
    manifest: dict | None = None,
    _transition_seen: tuple[str, ...] = (),
    _transition_depth: int = 0,
) -> list[str]:
    # Bound traversal before reading another snapshot, including malformed cycles.
    epoch_id = str(epoch.get("epoch_id") or "")
    if epoch_id in _transition_seen:
        return ["epoch_transition_cycle"]
    if len(_transition_seen) > EPOCH_CHAIN_RESOURCE_BOUND:
        return ["epoch_transition_chain_resource_bound"]          # resource failure with its own reason: never an approval quota or a grant reset
    if _transition_depth > 8:
        return ["epoch_transition_depth_exceeded"]                # legacy (non-standing) hops keep their historical bound
    failures = []
    manifest = manifest or json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    failures.extend(_epoch_manifest_shape(manifest))
    if epoch.get("status") != "ACTIVE":
        failures.append("prospective_epoch_not_active")
    if epoch.get("schema_version") != PROSPECTIVE_EPOCH_SCHEMA_VERSION:
        failures.append("epoch_schema_incomplete")
    policy_path = Path(str(epoch.get("policy_path") or ""))
    try:
        if not policy_path.is_file() or _sha256_file(policy_path) != str(epoch.get("policy_sha256") or "").upper():
            failures.append("epoch_policy_hash_mismatch")
    except OSError:
        failures.append("epoch_policy_invalid")
    for field in ("epoch_id", "effective_at", "source_sha", "scope_boundary", "original_incident_identity", "audit_identity", "acceptance_conditions"):
        if not epoch.get(field):
            failures.append(f"epoch_provenance_missing:{field}")
    release_budget = epoch.get("release_task_budget")
    try:
        budget_task, budget_version, budget_approval = _release_budget_spec(release_budget.get("task_id")) if isinstance(release_budget, dict) else (None, None, None)
    except ValueError:
        budget_task, budget_version, budget_approval = None, None, None
    if release_budget is not None and (
        not isinstance(release_budget, dict)
        or release_budget.get("task_id") != budget_task
        or not _release_budget_record_is_valid(release_budget, budget_task, budget_approval)
        or release_budget.get("terminal_limit_bytes") != PROJECT_SIZE_LIMIT_BYTES
        or release_budget.get("source_sha") != epoch.get("source_sha")
        or release_budget.get("scope_path") != str(_task_scope_path(ROOT, budget_task, budget_version))
    ):
        failures.append("release_task_budget_invalid")
    rollback_value = epoch.get("rollback")
    rollback = rollback_value if isinstance(rollback_value, dict) else {}
    if not isinstance(rollback_value, dict):
        failures.append("rollback_record_invalid")
    rollback_path = Path(str(rollback.get("path") or ""))
    rollback_size = None
    if not rollback_path.is_file():
        failures.append("rollback_snapshot_missing")
    else:
        try:
            rollback_size = len(snapshot_bytes(rollback_path))
            if _sha256_file(rollback_path) != str(rollback.get("sha256") or "").upper():
                failures.append("rollback_snapshot_hash_mismatch")
            if rollback_size != rollback.get("bytes"):
                failures.append("rollback_snapshot_size_mismatch")
        except OSError:
            failures.append("rollback_snapshot_unreadable")
    rollback_metadata_path = Path(str(epoch.get("rollback_metadata_path") or ""))
    if not rollback_metadata_path.is_file():
        failures.append("rollback_metadata_missing")
    else:
        try:
            if _sha256_file(rollback_metadata_path) != str(epoch.get("rollback_metadata_sha256") or "").upper():
                failures.append("rollback_metadata_hash_mismatch")
            rollback_metadata = _read_json_cached(rollback_metadata_path)
            if rollback_metadata.get("rollback") != rollback:
                failures.append("rollback_metadata_record_mismatch")
            if rollback_metadata.get("reset_provenance") != epoch.get("reset_provenance"):
                failures.append("rollback_metadata_reset_record_mismatch")
            if rollback_metadata.get("transition_provenance") != epoch.get("transition_provenance"):
                failures.append("rollback_metadata_transition_record_mismatch")
            if rollback_metadata.get("rebaseline_provenance") != epoch.get("rebaseline_provenance"):
                failures.append("rollback_metadata_rebaseline_record_mismatch")
        except (OSError, json.JSONDecodeError):
            failures.append("rollback_metadata_invalid")
    reset = epoch.get("reset_provenance")
    if reset is not None:
        rollback_absent = rollback.get("manifest_absent") is True
        expected_manifest_state = "ABSENT" if rollback_absent else "PRESENT"
        expected_manifest_sha = None if rollback_absent else rollback.get("sha256")
        reset_record = reset if isinstance(reset, dict) else {}
        valid_reset = isinstance(reset, dict) and (
            reset_record.get("status") == "OWNER_AUTHORIZED_RESET"
            and reset_record.get("owner_reported_reset") == {"manifest": "ABSENT", "incident": "REMOVED"}
            and reset_record.get("manifest_before") == expected_manifest_state
            and reset_record.get("manifest_before_sha256") == expected_manifest_sha
            and reset_record.get("manifest_before_bytes") == rollback.get("bytes")
            and isinstance(reset_record.get("incident_before"), dict)
            and reset_record.get("incident_before", {}).get("status") == "MISSING"
            and reset_record.get("historical_hygiene") == "NOT_RECOVERABLE/UNVERIFIABLE"
            and isinstance(reset_record.get("authorization"), str)
            and bool(reset_record.get("authorization", "").strip())
            and reset_record.get("incident_before") == epoch.get("original_incident_identity")
        )
        if not valid_reset:
            failures.append("owner_reset_record_invalid")
        rollback_matches_reset_state = bool(
            isinstance(reset, dict)
            and reset_record.get("manifest_before") == expected_manifest_state
            and reset_record.get("manifest_before_sha256") == expected_manifest_sha
            and reset_record.get("manifest_before_bytes") == rollback.get("bytes")
            and (
                (rollback_absent and rollback.get("bytes") == 0 and rollback_size == 0)
                or (not rollback_absent and rollback.get("bytes", 0) > 0)
            )
        )
        if not rollback_matches_reset_state:
            failures.append("owner_reset_rollback_metadata_invalid")
        try:
            policy_path = Path(str(epoch.get("policy_path") or ""))
            policy_doc = _read_json_cached(policy_path)
            if _sha256_file(policy_path) != str(epoch.get("policy_sha256") or "").upper():
                failures.append("epoch_policy_hash_mismatch")
            if policy_doc.get("reset_provenance") != reset:
                failures.append("epoch_policy_reset_record_mismatch")
        except (OSError, json.JSONDecodeError):
            failures.append("epoch_policy_invalid")
    elif "transition_provenance" not in epoch and "rebaseline_provenance" not in epoch:
        fresh_clone = epoch.get("fresh_public_clone_provenance")
        if fresh_clone is None:
            if _incident_identity().get("status") != "PASS":
                failures.append("incident_preservation_failed")
        else:
            current_incident = _incident_identity()
            rollback_absent = rollback.get("manifest_absent") is True
            expected_manifest_state = "ABSENT" if rollback_absent else "PRESENT"
            expected_manifest_sha = None if rollback_absent else rollback.get("sha256")
            if not isinstance(fresh_clone, dict) or (
                fresh_clone.get("status") != "FRESH_PUBLIC_CLONE_NO_PRIVATE_HISTORY"
                or fresh_clone.get("incident_before") != epoch.get("original_incident_identity")
                or current_incident != epoch.get("original_incident_identity")
                or current_incident.get("status") != "MISSING"
                or fresh_clone.get("manifest_before") != expected_manifest_state
                or fresh_clone.get("manifest_before_sha256") != expected_manifest_sha
                or fresh_clone.get("manifest_before_bytes") != rollback.get("bytes")
                or fresh_clone.get("historical_hygiene") != "UNKNOWN"
                or fresh_clone.get("imports_or_reconstruction") is not False
                or epoch.get("historical_hygiene") != "UNKNOWN"
            ):
                failures.append("fresh_public_clone_record_invalid")
            try:
                policy_doc = _read_json_cached(policy_path)
                if policy_doc.get("fresh_public_clone_provenance") != fresh_clone:
                    failures.append("epoch_policy_fresh_clone_record_mismatch")
                rollback_meta = _read_json_cached(rollback_metadata_path)
                if rollback_meta.get("fresh_public_clone_provenance") != fresh_clone:
                    failures.append("rollback_metadata_fresh_clone_record_mismatch")
            except (OSError, json.JSONDecodeError):
                failures.append("fresh_public_clone_record_unreadable")
    if "transition_provenance" in epoch:
        standing = _transition_is_standing(epoch.get("transition_provenance"))
        try:
            failures.extend(_epoch_transition_provenance_failures(
                epoch, manifest, rollback, rollback_path, _transition_seen + (epoch_id,), _transition_depth if standing else _transition_depth + 1
            ))
        except RecursionError:
            failures.append("epoch_transition_chain_resource_bound")
    if "rebaseline_provenance" in epoch:
        failures.extend(_epoch_rebaseline_provenance_failures(
            epoch, manifest, rollback, rollback_path, _transition_seen + (epoch_id,)
        ))
    ledger_value = epoch.get("ledger")
    ledger = ledger_value if isinstance(ledger_value, dict) else {}
    if not isinstance(ledger_value, dict):
        failures.append("prospective_ledger_record_invalid")
    ledger_path = Path(str(ledger.get("path") or ""))
    if not ledger_path.is_file():
        failures.append("prospective_ledger_missing")
    elif _sha256_file(ledger_path) != str(ledger.get("sha256") or "").upper():
        failures.append("prospective_ledger_hash_mismatch")
    return failures


def _epoch_transition_provenance_failures(
    epoch: dict, manifest: dict, rollback: dict, rollback_path: Path, transition_seen: tuple[str, ...], transition_depth: int
) -> list[str]:
    failures = []
    try:
        task_id, version, approval = _release_budget_spec(epoch.get("release_task_budget", {}).get("task_id"))
    except ValueError:
        return ["epoch_transition_provenance_invalid"]
    transition = epoch.get("transition_provenance")
    if not isinstance(transition, dict):
        return ["epoch_transition_provenance_invalid"]
    previous_id = str(transition.get("previous_epoch_id") or "")
    previous_sha = str(transition.get("previous_source_sha") or "")
    target_sha = str(transition.get("target_source_sha") or "")
    previous_manifest_sha = str(transition.get("previous_manifest_sha256") or "").upper()
    release_budget = epoch.get("release_task_budget")
    if (
        not _valid_epoch_id(previous_id)
        or not _valid_git_sha(previous_sha)
        or not _valid_git_sha(target_sha)
        or target_sha != str(epoch.get("source_sha") or "")
        or previous_sha == target_sha
        or previous_manifest_sha != str(rollback.get("sha256") or "").upper()
        or rollback.get("manifest_absent") is not False
        # An epoch transition is immutable. Later measured allocation changes
        # may update the current approval, so validate it against this exact
        # epoch's independently validated current or retained legacy budget.
        or not isinstance(release_budget, dict)
        or not _release_budget_record_is_valid(release_budget, task_id, approval)
        or transition.get("owner_authorization") != release_budget.get("owner_approval")
        or transition.get("historical_hygiene") != "NOT_RECOVERABLE/UNVERIFIABLE"
        or release_budget.get("task_id") != task_id
    ):
        failures.append("epoch_transition_provenance_invalid")
        return failures
    try:
        previous_manifest = _read_json_cached(rollback_path, project=_project_epoch_chain_manifest)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return ["epoch_transition_previous_manifest_invalid"]
    previous_epoch = previous_manifest.get("prospective_epoch") if isinstance(previous_manifest, dict) else None
    if (
        not isinstance(previous_epoch, dict)
        or previous_epoch.get("epoch_id") != previous_id
        or previous_epoch.get("source_sha") != previous_sha
        or previous_epoch.get("original_incident_identity") != transition.get("incident_identity")
        or epoch.get("original_incident_identity") != transition.get("incident_identity")
        or _incident_identity() != transition.get("incident_identity")
    ):
        failures.append("epoch_transition_previous_identity_mismatch")
        return failures
    previous_task_id = str((previous_epoch.get("release_task_budget") or {}).get("task_id") or "")
    if (
        not _git_is_ancestor(previous_sha, target_sha)
        or not _epoch_transition_versions_valid(previous_task_id, task_id, previous_sha, target_sha)
    ):
        failures.append("epoch_transition_source_lineage_invalid")
    if "standing_policy" in transition and not _standing_policy_record_valid(transition, previous_epoch, release_budget, task_id):
        failures.append("epoch_transition_standing_policy_invalid")
    old_failures = _epoch_verify_files(
        previous_epoch, manifest=previous_manifest, _transition_seen=transition_seen,
        _transition_depth=transition_depth,
    )
    if old_failures:
        failures.extend(f"epoch_transition_previous_invalid:{item}" for item in old_failures)
    try:
        policy_path = Path(str(epoch.get("policy_path") or ""))
        policy_doc = _read_json_cached(policy_path)
        if _sha256_file(policy_path) != str(epoch.get("policy_sha256") or "").upper():
            failures.append("epoch_policy_hash_mismatch")
        if policy_doc.get("transition_provenance") != transition:
            failures.append("epoch_policy_transition_record_mismatch")
    except (OSError, json.JSONDecodeError):
        failures.append("epoch_policy_invalid")
    previous_artifacts = previous_manifest.get("artifacts")
    current_artifacts = manifest.get("artifacts")
    if not isinstance(previous_artifacts, list) or not isinstance(current_artifacts, list):
        failures.append("epoch_transition_prior_registry_records_invalid")
        return failures
    previous_scope_prefix = "artifact-registry-epoch:"
    prior_epoch_records = [
        item for item in previous_artifacts
        if isinstance(item, dict) and str(item.get("id") or "").startswith(previous_scope_prefix)
    ]
    prior_ids = {item.get("id") for item in prior_epoch_records}
    current_epoch_records = [
        item for item in current_artifacts
        if isinstance(item, dict) and item.get("id") in prior_ids
    ]
    if not prior_epoch_records or current_epoch_records != prior_epoch_records:
        failures.append("epoch_transition_prior_epoch_records_changed")
    return failures


def _epoch_rebaseline_provenance_failures(
    epoch: dict, manifest: dict, rollback: dict, rollback_path: Path, rebaseline_seen: tuple[str, ...]
) -> list[str]:
    failures = []
    record = epoch.get("rebaseline_provenance")
    if not isinstance(record, dict):
        return ["epoch_rebaseline_provenance_invalid"]
    previous_id = str(record.get("previous_epoch_id") or "")
    previous_sha = str(record.get("previous_source_sha") or "")
    target_sha = str(record.get("target_source_sha") or "")
    rollback_sha = str(rollback.get("sha256") or "").upper()
    authorization_id = record.get("authorization_id")
    authority = EPOCH_REBASELINE_AUTHORIZATIONS.get(authorization_id) if isinstance(authorization_id, str) else None
    if (
        authority is None
        or not _valid_epoch_id(previous_id)
        or not _valid_git_sha(previous_sha)
        or not _valid_git_sha(target_sha)
        or target_sha != str(epoch.get("source_sha") or "")
        or previous_sha == target_sha
        or str(record.get("previous_manifest_sha256") or "").upper() != rollback_sha
        or rollback.get("manifest_absent") is not False
        or record.get("owner_authorization") != authority[2]
        or record.get("historical_hygiene") != "NOT_RECOVERABLE/UNVERIFIABLE"
        or not isinstance(epoch.get("release_task_budget"), dict)
        or epoch.get("release_task_budget", {}).get("task_id") != authority[0]
    ):
        failures.append("epoch_rebaseline_provenance_invalid")
        return failures
    try:
        previous_manifest = _read_json_cached(rollback_path, project=_project_epoch_chain_manifest)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return ["epoch_rebaseline_previous_manifest_invalid"]
    previous_epoch = previous_manifest.get("prospective_epoch") if isinstance(previous_manifest, dict) else None
    if (
        not isinstance(previous_epoch, dict)
        or previous_epoch.get("epoch_id") != previous_id
        or previous_epoch.get("source_sha") != previous_sha
        or previous_epoch.get("original_incident_identity") != epoch.get("original_incident_identity")
        or record.get("incident_identity") != epoch.get("original_incident_identity")
        or _incident_identity() != record.get("incident_identity")
        or not _rebaseline_prior_task_allowed((previous_epoch.get("release_task_budget") or {}).get("task_id"), authority[0], authorization_id)
    ):
        failures.append("epoch_rebaseline_previous_identity_mismatch")
        return failures
    if (
        not _git_is_ancestor(previous_sha, target_sha)
        or not _rebaseline_versions_match(previous_sha, target_sha, authority[1], authorization_id)
    ):
        failures.append("epoch_rebaseline_source_lineage_invalid")
    if _rebaseline_approval_consumed(
        previous_epoch, manifest=previous_manifest, authorization_id=authorization_id, seen=rebaseline_seen
    ):
        failures.append("epoch_rebaseline_approval_already_consumed")
    # A rebaseline resets only the hop counter. The global identity set crosses
    # the boundary so a corrupt old chain cannot point back into the new root.
    old_failures = _epoch_verify_files(
        previous_epoch,
        manifest=previous_manifest,
        _transition_seen=rebaseline_seen,
        _transition_depth=0,
    )
    if old_failures:
        failures.extend(f"epoch_rebaseline_previous_invalid:{item}" for item in old_failures)
    try:
        policy_path = Path(str(epoch.get("policy_path") or ""))
        policy_doc = _read_json_cached(policy_path)
        if _sha256_file(policy_path) != str(epoch.get("policy_sha256") or "").upper():
            failures.append("epoch_policy_hash_mismatch")
        if policy_doc.get("rebaseline_provenance") != record:
            failures.append("epoch_policy_rebaseline_record_mismatch")
    except (OSError, json.JSONDecodeError):
        failures.append("epoch_policy_invalid")
    previous_artifacts = previous_manifest.get("artifacts")
    current_artifacts = manifest.get("artifacts")
    if not isinstance(previous_artifacts, list) or not isinstance(current_artifacts, list):
        failures.append("epoch_rebaseline_prior_registry_records_invalid")
        return failures
    epoch_prefix = "artifact-registry-epoch:"
    prior_epoch_records = [
        item for item in previous_artifacts
        if isinstance(item, dict) and str(item.get("id") or "").startswith(epoch_prefix)
    ]
    prior_epoch_ids = {item.get("id") for item in prior_epoch_records}
    current_epoch_records = [
        item for item in current_artifacts
        if isinstance(item, dict) and item.get("id") in prior_epoch_ids
    ]
    if not prior_epoch_records or current_epoch_records != prior_epoch_records:
        failures.append("epoch_rebaseline_prior_epoch_records_changed")
    return failures


def _rebaseline_approval_consumed(
    epoch: dict, *, manifest: dict, authorization_id: str, seen: tuple[str, ...] = ()
) -> bool:
    """Route the single-use check to the rule of the named approval."""

    if authorization_id == RELEASE_TASK_EPOCH_REBASELINE_APPROVAL_ID:
        return _epoch_rebaseline_authorization_consumed(epoch, manifest=manifest, seen=seen)
    return _epoch_rebaseline_approval_used(epoch, manifest=manifest, authorization_id=authorization_id, seen=seen)


def _epoch_rebaseline_approval_used(
    epoch: dict, *, manifest: dict, authorization_id: str, seen: tuple[str, ...] = (), depth: int = 0
) -> bool:
    """True when this exact approval already started a chain behind ``epoch``.

    Walks ordinary transitions and earlier rebaselines back to the chain origin.
    A different approval does not consume this one; unreadable or malformed
    history fails closed as consumed.
    """

    epoch_id = str(epoch.get("epoch_id") or "")
    # Cycle, malformed or unreadable history fails closed as consumed.  The depth cap is the shared RESOURCE bound (not the former 256): a long
    # standing-policy chain must never turn the single-use check into an indirect approval quota.
    if not epoch_id or epoch_id in seen or depth > EPOCH_CHAIN_RESOURCE_BOUND:
        return True
    rebaseline = epoch.get("rebaseline_provenance")
    if rebaseline is not None:
        if not isinstance(rebaseline, dict) or rebaseline.get("authorization_id") == authorization_id:
            return True
        previous_id = rebaseline.get("previous_epoch_id")
    else:
        transition = epoch.get("transition_provenance")
        if transition is None:
            return False
        if not isinstance(transition, dict):
            return True
        previous_id = transition.get("previous_epoch_id")
    rollback = epoch.get("rollback")
    if not isinstance(rollback, dict) or rollback.get("manifest_absent") is not False:
        return True
    try:
        old_manifest = _read_json_cached(Path(str(rollback.get("path") or "")), project=_project_epoch_chain_manifest)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return True
    old_epoch = old_manifest.get("prospective_epoch") if isinstance(old_manifest, dict) else None
    if not isinstance(old_epoch, dict) or old_epoch.get("epoch_id") != previous_id:
        return True
    try:
        return _epoch_rebaseline_approval_used(
            old_epoch,
            manifest=old_manifest,
            authorization_id=authorization_id,
            seen=seen + (epoch_id,),
            depth=depth + 1,
        )
    except RecursionError:
        return True


def _epoch_rebaseline_authorization_consumed(
    epoch: dict, *, manifest: dict, seen: tuple[str, ...] = (), depth: int = 0
) -> bool:
    epoch_id = str(epoch.get("epoch_id") or "")
    if not epoch_id or epoch_id in seen or depth > 8:
        return True
    if epoch.get("rebaseline_provenance") is not None:
        return True
    transition = epoch.get("transition_provenance")
    if not isinstance(transition, dict):
        return False
    rollback = epoch.get("rollback")
    if not isinstance(rollback, dict) or rollback.get("manifest_absent") is not False:
        return True
    try:
        old_manifest = _read_json_cached(Path(str(rollback.get("path") or "")), project=_project_epoch_chain_manifest)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return True
    old_epoch = old_manifest.get("prospective_epoch") if isinstance(old_manifest, dict) else None
    if not isinstance(old_epoch, dict) or old_epoch.get("epoch_id") != transition.get("previous_epoch_id"):
        return True
    return _epoch_rebaseline_authorization_consumed(
        old_epoch,
        manifest=old_manifest,
        seen=seen + (epoch_id,),
        depth=depth + 1,
    )


def verify_prospective_epoch(*, _allow_pending_scope: Path | None = None) -> dict:
    """Verify the active prospective epoch without writing any file."""

    manifest, _raw_manifest, manifest_errors = _strict_registry_snapshot()
    if manifest_errors:
        return {"status": "PROVEN_BLOCKED", "ok": False, "reasons": manifest_errors}
    epoch = manifest.get("prospective_epoch")
    if not isinstance(epoch, dict):
        return {"status": "PROVEN_BLOCKED", "ok": False, "reasons": ["no_active_prospective_epoch"]}
    reasons = _epoch_verify_files(epoch, manifest=manifest)
    reasons.extend(_prospective_epoch_pending_reasons(manifest, allow_pending_scope=_allow_pending_scope))
    state = _git_repository_state()
    if state.get("head") != epoch.get("source_sha"):
        reasons.append("active_epoch_source_sha_mismatch")
    if state.get("dirty"):
        reasons.append("working_tree_dirty")
    return {
        "status": "PASS" if not reasons else "PROVEN_BLOCKED",
        "ok": not reasons,
        "epoch_id": epoch.get("epoch_id"),
        "reasons": reasons,
        "manifest_sha256": _sha256_file(MANIFEST_PATH) if MANIFEST_PATH.is_file() else None,
    }


def activate_prospective_epoch(
    *,
    dry_run: bool = True,
    epoch_id: str | None = None,
    source_sha: str | None = None,
    owner_reset_authorization: str | None = None,
    fresh_public_clone: bool = False,
    release_task_id: str | None = None,
    transition_from_epoch_id: str | None = None,
    expected_manifest_sha256: str | None = None,
    owner_transition_authorization: str | None = None,
    rebaseline_from_epoch_id: str | None = None,
    owner_rebaseline_authorization_id: str | None = None,
    owner_rebaseline_authorization: str | None = None,
    timeout_seconds: float = DEFAULT_INVENTORY_TIMEOUT_SECONDS,
    max_items: int = DEFAULT_INVENTORY_MAX_ITEMS,
) -> dict:
    """Plan or apply one additive, no-delete prospective registry epoch."""

    manifest, raw_manifest, manifest_errors = _strict_registry_snapshot()
    manifest_existed = os.path.lexists(MANIFEST_PATH)
    reasons = list(manifest_errors)
    reasons.extend(_epoch_manifest_shape(manifest))
    transition_requested = any(
        value is not None
        for value in (
            transition_from_epoch_id,
            owner_transition_authorization,
        )
    )
    rebaseline_requested = any(value is not None for value in (
        rebaseline_from_epoch_id,
        owner_rebaseline_authorization_id,
        owner_rebaseline_authorization,
    ))
    if transition_requested and rebaseline_requested:
        reasons.append("epoch_transition_modes_conflict")
    if fresh_public_clone and (transition_requested or rebaseline_requested):
        reasons.append("fresh_public_clone_transition_mode_conflict")
    if expected_manifest_sha256 is not None and not (transition_requested or rebaseline_requested):
        reasons.append("epoch_authorized_mode_required_for_manifest_cas")
    if rebaseline_requested and not all((
        rebaseline_from_epoch_id,
        expected_manifest_sha256,
        owner_rebaseline_authorization_id,
        owner_rebaseline_authorization,
        release_task_id,
    )):
        reasons.append("epoch_rebaseline_arguments_incomplete")
    rebaseline_authority = EPOCH_REBASELINE_AUTHORIZATIONS.get(owner_rebaseline_authorization_id) if isinstance(owner_rebaseline_authorization_id, str) else None
    rebaseline_task_id, rebaseline_version = (
        rebaseline_authority[:2] if rebaseline_authority is not None else (RELEASE_TASK_BUDGET_ID, "0.1.5")
    )
    if rebaseline_requested and release_task_id != rebaseline_task_id:
        reasons.append("epoch_rebaseline_release_task_required")
    if transition_requested and not all(
        (
            transition_from_epoch_id,
            expected_manifest_sha256,
            owner_transition_authorization,
            release_task_id,
        )
    ):
        reasons.append("epoch_transition_arguments_incomplete")
    if transition_requested and release_task_id not in (RELEASE_TASK_BUDGET_ID, RELEASE_TASK_016_BUDGET_ID, RELEASE_TASK_017_BUDGET_ID, RELEASE_TASK_018_BUDGET_ID, RELEASE_TASK_019_BUDGET_ID, RELEASE_TASK_010_BUDGET_ID, RELEASE_TASK_011_BUDGET_ID, RELEASE_TASK_012_BUDGET_ID, RELEASE_TASK_013_BUDGET_ID, RELEASE_TASK_014_BUDGET_ID, RELEASE_TASK_015_BUDGET_ID, DEV_RESOURCES_TASK_ID, RELEASE_TASK_0116_BUDGET_ID, RELEASE_TASK_0117_BUDGET_ID, RELEASE_TASK_0118_BUDGET_ID, RELEASE_TASK_0119_BUDGET_ID, RELEASE_TASK_0120_BUDGET_ID, RELEASE_TASK_0121_BUDGET_ID, RELEASE_TASK_0122_BUDGET_ID, RELEASE_TASK_0123_BUDGET_ID, RELEASE_TASK_0124_BUDGET_ID, RELEASE_TASK_0125_BUDGET_ID, RELEASE_TASK_0126_BUDGET_ID, RELEASE_TASK_0127_BUDGET_ID, RELEASE_TASK_0128_BUDGET_ID, RELEASE_TASK_0129_BUDGET_ID, RELEASE_TASK_0130_BUDGET_ID, RELEASE_TASK_0131_BUDGET_ID, RELEASE_TASK_0132_BUDGET_ID, RELEASE_TASK_0133_BUDGET_ID, RELEASE_TASK_0134_BUDGET_ID, RELEASE_TASK_0135_BUDGET_ID, RELEASE_TASK_0136_BUDGET_ID, RELEASE_TASK_0137_BUDGET_ID, RELEASE_TASK_0138_BUDGET_ID, RELEASE_TASK_0139_BUDGET_ID, RELEASE_TASK_0140_BUDGET_ID, RELEASE_TASK_0141_BUDGET_ID, RELEASE_TASK_0142_BUDGET_ID, RELEASE_TASK_0143_BUDGET_ID, RELEASE_TASK_0144_BUDGET_ID, RELEASE_TASK_0145_BUDGET_ID, RELEASE_TASK_0146_BUDGET_ID, RELEASE_TASK_0147_BUDGET_ID, RELEASE_TASK_0148_BUDGET_ID, RELEASE_TASK_0149_BUDGET_ID, RELEASE_TASK_0150_BUDGET_ID, RELEASE_TASK_0151_BUDGET_ID):
        reasons.append("epoch_transition_release_task_required")
    state = _git_repository_state()
    expected_sha = str(source_sha or state.get("head") or "").strip()
    if not expected_sha or state.get("head") != expected_sha:
        reasons.append("source_sha_mismatch")
    if state.get("dirty"):
        reasons.append("working_tree_dirty")
    if release_task_id is not None:
        if release_task_id not in (RELEASE_TASK_BUDGET_ID, RELEASE_TASK_016_BUDGET_ID, RELEASE_TASK_017_BUDGET_ID, RELEASE_TASK_018_BUDGET_ID, RELEASE_TASK_019_BUDGET_ID, RELEASE_TASK_010_BUDGET_ID, RELEASE_TASK_011_BUDGET_ID, RELEASE_TASK_012_BUDGET_ID, RELEASE_TASK_013_BUDGET_ID, RELEASE_TASK_014_BUDGET_ID, RELEASE_TASK_015_BUDGET_ID, DEV_RESOURCES_TASK_ID, RELEASE_TASK_0116_BUDGET_ID, RELEASE_TASK_0117_BUDGET_ID, RELEASE_TASK_0118_BUDGET_ID, RELEASE_TASK_0119_BUDGET_ID, RELEASE_TASK_0120_BUDGET_ID, RELEASE_TASK_0121_BUDGET_ID, RELEASE_TASK_0122_BUDGET_ID, RELEASE_TASK_0123_BUDGET_ID, RELEASE_TASK_0124_BUDGET_ID, RELEASE_TASK_0125_BUDGET_ID, RELEASE_TASK_0126_BUDGET_ID, RELEASE_TASK_0127_BUDGET_ID, RELEASE_TASK_0128_BUDGET_ID, RELEASE_TASK_0129_BUDGET_ID, RELEASE_TASK_0130_BUDGET_ID, RELEASE_TASK_0131_BUDGET_ID, RELEASE_TASK_0132_BUDGET_ID, RELEASE_TASK_0133_BUDGET_ID, RELEASE_TASK_0134_BUDGET_ID, RELEASE_TASK_0135_BUDGET_ID, RELEASE_TASK_0136_BUDGET_ID, RELEASE_TASK_0137_BUDGET_ID, RELEASE_TASK_0138_BUDGET_ID, RELEASE_TASK_0139_BUDGET_ID, RELEASE_TASK_0140_BUDGET_ID, RELEASE_TASK_0141_BUDGET_ID, RELEASE_TASK_0142_BUDGET_ID, RELEASE_TASK_0143_BUDGET_ID, RELEASE_TASK_0144_BUDGET_ID, RELEASE_TASK_0145_BUDGET_ID, RELEASE_TASK_0146_BUDGET_ID, RELEASE_TASK_0147_BUDGET_ID, RELEASE_TASK_0148_BUDGET_ID, RELEASE_TASK_0149_BUDGET_ID, RELEASE_TASK_0150_BUDGET_ID, RELEASE_TASK_0151_BUDGET_ID):
            reasons.append("unsupported_release_task_budget")
        else:
            try:
                release_version = (ROOT / "VERSION.txt").read_text(encoding="utf-8").strip()
            except OSError:
                release_version = ""
            if release_version != _release_budget_spec(release_task_id)[1]:
                reasons.append("release_task_budget_version_mismatch")
    writer = _prospective_epoch_writer_status()
    if writer["active"]:
        reasons.append("registry_writer_active")
    reasons.extend(_prospective_epoch_pending_reasons(manifest))
    incident = _incident_identity()
    reset_provenance = None
    fresh_public_clone_provenance = None
    transition_provenance = None
    rebaseline_provenance = None
    active = manifest.get("prospective_epoch")
    if transition_requested or rebaseline_requested:
        if not isinstance(active, dict):
            reasons.append("active_epoch_required_for_transition")
        else:
            active_id = str(active.get("epoch_id") or "")
            active_sha = str(active.get("source_sha") or "")
            expected_manifest_sha = str(expected_manifest_sha256 or "").strip().upper()
            actual_manifest_sha = hashlib.sha256(raw_manifest or b"").hexdigest().upper()
            expected_active_id = rebaseline_from_epoch_id if rebaseline_requested else transition_from_epoch_id
            if active_id != str(expected_active_id or ""):
                reasons.append("epoch_rebaseline_active_id_mismatch" if rebaseline_requested else "transition_active_epoch_id_mismatch")
            if not expected_manifest_sha or expected_manifest_sha != actual_manifest_sha:
                reasons.append("transition_manifest_hash_mismatch")
            if epoch_id and epoch_id == active_id:
                reasons.append("transition_new_epoch_id_must_differ")
            if transition_requested and owner_transition_authorization != _release_budget_spec(release_task_id)[2]:
                reasons.append("transition_owner_authorization_invalid")
            if rebaseline_requested:
                if rebaseline_authority is None:
                    reasons.append("epoch_rebaseline_approval_id_invalid")
                    reasons.append("epoch_rebaseline_owner_authorization_invalid")
                else:
                    if owner_rebaseline_authorization != rebaseline_authority[2]:
                        reasons.append("epoch_rebaseline_owner_authorization_invalid")
                    if _rebaseline_approval_consumed(
                        active, manifest=manifest, authorization_id=owner_rebaseline_authorization_id
                    ):
                        reasons.append("epoch_rebaseline_approval_already_consumed")
            if active.get("scope_boundary") != _epoch_scope_boundary():
                reasons.append("transition_scope_boundary_invalid")
            if _epoch_verify_files(
                active,
                manifest=manifest,
                _transition_seen=(str(epoch_id or ""),),
                _transition_depth=0 if rebaseline_requested else 1,
            ):
                reasons.append("transition_active_epoch_integrity_failed")
            release_budget = active.get("release_task_budget")
            previous_task_id = str(release_budget.get("task_id") or "") if isinstance(release_budget, dict) else ""
            if not _epoch_transition_tasks_compatible(previous_task_id, str(release_task_id or "")):
                reasons.append("transition_active_epoch_release_task_mismatch")
            if not rebaseline_requested:
                if not _valid_git_sha(active_sha) or active_sha == expected_sha or not _git_is_ancestor(active_sha, expected_sha):
                    reasons.append("transition_source_not_descendant")
                if not _epoch_transition_versions_valid(previous_task_id, str(release_task_id or ""), active_sha, expected_sha):
                    reasons.append("transition_source_version_mismatch")
            if incident != active.get("original_incident_identity"):
                reasons.append("transition_incident_identity_changed")
            if rebaseline_requested:
                if not _rebaseline_prior_task_allowed(previous_task_id, rebaseline_task_id, owner_rebaseline_authorization_id):
                    reasons.append("epoch_rebaseline_active_task_mismatch")
                if not _valid_git_sha(active_sha) or active_sha == expected_sha or not _git_is_ancestor(active_sha, expected_sha):
                    reasons.append("epoch_rebaseline_source_not_descendant")
                if not _rebaseline_versions_match(active_sha, expected_sha, rebaseline_version, owner_rebaseline_authorization_id):
                    reasons.append("epoch_rebaseline_source_version_mismatch")
                rebaseline_provenance = {
                    "previous_epoch_id": active_id,
                    "previous_source_sha": active_sha,
                    "target_source_sha": expected_sha,
                    "previous_manifest_sha256": actual_manifest_sha,
                    "incident_identity": active.get("original_incident_identity"),
                    "authorization_id": owner_rebaseline_authorization_id,
                    "owner_authorization": owner_rebaseline_authorization,
                    "historical_hygiene": "NOT_RECOVERABLE/UNVERIFIABLE",
                }
            else:
                transition_provenance = {
                    "previous_epoch_id": active_id,
                    "previous_source_sha": active_sha,
                    "target_source_sha": expected_sha,
                    "previous_manifest_sha256": actual_manifest_sha,
                    "incident_identity": active.get("original_incident_identity"),
                    "owner_authorization": owner_transition_authorization,
                    "historical_hygiene": "NOT_RECOVERABLE/UNVERIFIABLE",
                }
                new_budget_spec = _release_budget_spec(release_task_id) if release_task_id else None
                if (
                    release_task_id in STANDING_TRANSITION_POLICY_TASKS
                    and isinstance(release_budget, dict)
                    and new_budget_spec is not None
                    and release_budget.get("task_id") == release_task_id
                    and release_budget.get("owner_approval") == new_budget_spec[2]
                    and release_budget.get("limit_bytes") == _release_task_budget_limit(release_task_id)
                    and release_budget.get("scope_path") == str(_task_scope_path(ROOT, release_task_id, new_budget_spec[1]))
                ):
                    previous_standing = ((active.get("transition_provenance") or {}).get("standing_policy") or {}) if isinstance(active.get("transition_provenance"), dict) else {}
                    previous_ordinal = previous_standing.get("ordinal") if isinstance(previous_standing.get("ordinal"), int) else 0
                    transition_provenance["standing_policy"] = {
                        "id": STANDING_TRANSITION_POLICY_ID,
                        "text": STANDING_TRANSITION_POLICY_TEXT,
                        "ordinal": previous_ordinal + 1,
                    }
    elif incident.get("status") == "MISSING":
        if fresh_public_clone:
            if str(owner_reset_authorization or "").strip():
                reasons.append("fresh_public_clone_owner_reset_mode_conflict")
            fresh_public_clone_provenance = {
                "status": "FRESH_PUBLIC_CLONE_NO_PRIVATE_HISTORY",
                "incident_before": incident,
                "manifest_before": "PRESENT" if manifest_existed else "ABSENT",
                "manifest_before_sha256": hashlib.sha256(raw_manifest).hexdigest().upper() if raw_manifest is not None else None,
                "manifest_before_bytes": len(raw_manifest or b""),
                "historical_hygiene": "UNKNOWN",
                "imports_or_reconstruction": False,
            }
        else:
            authorization = str(owner_reset_authorization or "").strip()
            if not authorization:
                reasons.append("owner_reset_authorization_required")
            else:
                reset_provenance = {
                    "status": "OWNER_AUTHORIZED_RESET",
                    "authorization": authorization,
                    "owner_reported_reset": {"manifest": "ABSENT", "incident": "REMOVED"},
                    "manifest_before": "PRESENT" if manifest_existed else "ABSENT",
                    "manifest_before_sha256": hashlib.sha256(raw_manifest).hexdigest().upper() if raw_manifest is not None else None,
                    "manifest_before_bytes": len(raw_manifest or b""),
                    "incident_before": incident,
                    "historical_hygiene": "NOT_RECOVERABLE/UNVERIFIABLE",
                }
    elif fresh_public_clone:
        reasons.append("fresh_public_clone_requires_missing_private_history")
    elif incident.get("status") != "PASS":
        reasons.append("incident_preservation_failed")
    if isinstance(active, dict):
        if transition_requested or rebaseline_requested:
            pass
        elif epoch_id and str(active.get("epoch_id")) == str(epoch_id):
            if active.get("source_sha") != expected_sha:
                reasons.append("active_epoch_source_sha_mismatch")
                active = None
            elif reasons or state.get("dirty"):
                active = None
            else:
                verification = verify_prospective_epoch()
                if verification.get("ok"):
                    verification["idempotent"] = True
                    return verification
                reasons.extend(verification.get("reasons", []))
                active = None
        else:
            reasons.append("conflicting_active_epoch")
    if epoch_id is None:
        epoch_id = f"epoch-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:12]}"
    if not _valid_epoch_id(epoch_id):
        reasons.append("invalid_epoch_id")
    effective_at = utc_now()
    boundary = _epoch_scope_boundary()
    budget = InventoryBudget(timeout_seconds=timeout_seconds, max_items=max_items)
    inventory = snapshot_tree(WORK_ROOT, budget=budget, include_hashes=False, skip_retained=False)
    if not inventory.get("complete") or budget.failure:
        reasons.append("current_inventory_incomplete_or_budget_limited")
    reconciled = reconcile_registry(persist=False, budget=budget, inventory=inventory)
    if not reconciled.get("inventory_complete"):
        reasons.append("registry_reconciliation_incomplete")
    if _epoch_blocking_metadata_issues(reconciled):
        reasons.append("registry_metadata_incomplete")
    items = _classify_prospective_inventory(inventory, reconciled)
    counts = {}
    for item in items:
        counts[item["lifecycle"]] = counts.get(item["lifecycle"], 0) + 1
    if fresh_public_clone and counts.get("UNKNOWN", 0):
        reasons.append("current_unknown_artifacts_present")
    plan = {
        "status": "PASS" if not reasons else "PROVEN_BLOCKED",
        "ok": not reasons,
        "dry_run": bool(dry_run),
        "epoch_id": epoch_id,
        "source_sha": expected_sha,
        "effective_at": effective_at,
        "scope_boundary": boundary,
        "incident": incident,
        "reset_provenance": reset_provenance,
        "fresh_public_clone_provenance": fresh_public_clone_provenance,
        "transition_provenance": transition_provenance,
        "rebaseline_provenance": rebaseline_provenance,
        "inventory_complete": bool(inventory.get("complete") and reconciled.get("inventory_complete")),
        "inventory_count": len(items),
        "counts": counts,
        "reasons": reasons,
        "historical_hygiene": "UNKNOWN" if fresh_public_clone_provenance is not None else "NOT_RECOVERABLE/UNVERIFIABLE",
        "deletions": [],
    }
    if dry_run or reasons:
        return plan

    lock = WORK_ROOT / ".artifact-registry-epoch.writer.lock"
    scope = _prospective_epoch_root() / str(epoch_id)
    scope_created = False
    committed = False
    manifest_mutated = False
    pending_manifest_bytes: bytes | None = None
    active_manifest_bytes: bytes | None = None
    transaction_result = None
    try:
        lock.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"epoch_id": epoch_id, "source_sha": expected_sha, "pid": os.getpid()}))
    except FileExistsError:
        plan["status"] = "PROVEN_BLOCKED"
        plan["ok"] = False
        plan["reasons"].append("registry_writer_active")
        return plan
    try:
        _current_manifest, current_raw_manifest, current_manifest_errors = _strict_registry_snapshot()
        if (
            current_manifest_errors
            or os.path.lexists(MANIFEST_PATH) != manifest_existed
            or current_raw_manifest != raw_manifest
        ):
            plan["status"] = "PROVEN_BLOCKED"
            plan["ok"] = False
            plan["reasons"].append("registry_state_changed_during_preflight")
            return plan
        if scope.exists():
            plan["status"] = "PROVEN_BLOCKED"
            plan["ok"] = False
            plan["reasons"].append("epoch_scope_already_exists")
            return plan
        scope.mkdir(parents=True)
        scope_created = True
        pending_path = scope / ".pending.json"
        pending_path.write_text(
            json.dumps(
                {
                    "epoch_id": epoch_id,
                    "source_sha": expected_sha,
                    "manifest_sha256": _sha256_file(MANIFEST_PATH) if MANIFEST_PATH.is_file() else None,
                    "state": "PENDING",
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        rollback_path = scope / "rollback_manifest.json"
        rollback_path.write_bytes(raw_manifest or b"")
        rollback = {
            "path": str(rollback_path),
            "sha256": _sha256_file(rollback_path),
            "bytes": len(raw_manifest or b""),
            "manifest_absent": raw_manifest is None,
            "artifact_count": len(manifest.get("artifacts", [])),
            "archive_count": len(manifest.get("archive", [])),
            "manifest_schema": {"version": manifest.get("version"), "schema_version": manifest.get("schema_version")},
            "source_sha": expected_sha,
            "captured_at": utc_now(),
            "provenance": {"scope_id": epoch_id, "run_id": epoch_id, "scope_root": str(scope), "registered_by": "cleanup_work_artifacts.py"},
        }
        current_manifest_matches = (
            not MANIFEST_PATH.exists()
            if raw_manifest is None
            else MANIFEST_PATH.is_file() and rollback["sha256"] == _sha256_file(MANIFEST_PATH)
        )
        if not current_manifest_matches:
            plan["status"] = "PROVEN_BLOCKED"
            plan["ok"] = False
            plan["reasons"].append("rollback_snapshot_hash_mismatch")
            return plan
        provenance = _epoch_provenance(
            epoch_id=epoch_id, source_sha=expected_sha, effective_at=effective_at,
            reset_provenance=reset_provenance,
            fresh_public_clone_provenance=fresh_public_clone_provenance,
            release_task_id=release_task_id,
        )
        if transition_provenance is not None:
            provenance["transition_provenance"] = dict(transition_provenance)
        if rebaseline_provenance is not None:
            provenance["rebaseline_provenance"] = dict(rebaseline_provenance)
        ledger = {
            "schema_version": 1,
            "epoch_id": epoch_id,
            "captured_at": effective_at,
            "source_sha": expected_sha,
            "scope_boundary": boundary,
            "inventory": inventory.get("inventory", {}),
            "inventory_complete": True,
            "item_count": len(items),
            "counts": counts,
            "items": items,
            "unknown_preserved": counts.get("UNKNOWN", 0),
            "historical_hygiene": "UNKNOWN" if fresh_public_clone_provenance is not None else "NOT_RECOVERABLE/UNVERIFIABLE",
            "no_deletion": True,
        }
        ledger_path = scope / "prospective_ledger.json"
        ledger_path.write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        policy_path = scope / "epoch_policy.json"
        policy_path.write_text(json.dumps(provenance, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        rollback_meta_path = scope / "rollback_metadata.json"
        rollback_meta_path.write_text(
            json.dumps(
                {
                    "rollback": rollback,
                    "reset_provenance": reset_provenance,
                    "fresh_public_clone_provenance": fresh_public_clone_provenance,
                    "transition_provenance": transition_provenance,
                    "rebaseline_provenance": rebaseline_provenance,
                },
                ensure_ascii=False,
                indent=2,
            ) + "\n",
            encoding="utf-8",
        )
        rollback_metadata_sha256 = _sha256_file(rollback_meta_path)
        created_inventory = snapshot_tree(WORK_ROOT, budget=InventoryBudget(timeout_seconds=timeout_seconds, max_items=max_items), include_hashes=False, skip_retained=False)
        deleted = sorted(set(inventory.get("items", {})) - set(created_inventory.get("items", {})))
        if not created_inventory.get("complete") or deleted:
            plan["status"] = "PROVEN_BLOCKED"
            plan["ok"] = False
            plan["reasons"].append("post_snapshot_incomplete_or_deletion_detected")
            plan["deletions"] = deleted
            return plan
        provenance["rollback"] = rollback
        provenance["ledger"] = {"path": str(ledger_path), "sha256": _sha256_file(ledger_path), "item_count": len(items), "counts": counts}
        provenance["policy_path"] = str(policy_path)
        provenance["rollback_metadata_path"] = str(rollback_meta_path)
        provenance["rollback_metadata_sha256"] = rollback_metadata_sha256
        policy_path.write_text(json.dumps(provenance, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        provenance["policy_sha256"] = _sha256_file(policy_path)
        next_manifest = dict(manifest)
        retained = []
        epoch_container = _prospective_epoch_root()
        epoch_container_key = _path_key(epoch_container)
        if not any(
            _path_key(Path(str(item.get("path") or ""))) == epoch_container_key
            for item in next_manifest.get("artifacts", [])
            if isinstance(item, dict) and item.get("path")
        ):
            retained.append({
                "id": "artifact-registry-epoch-container",
                "path": str(epoch_container),
                "kind": "directory",
                "created_by": "cleanup_work_artifacts.py",
                "owner": "cleanup_work_artifacts.py",
                "purpose": "retained root for prospective artifact registry epoch metadata",
                "created_at": effective_at,
                "bytes": dir_size_bytes(epoch_container),
                "status": "ACTIVE",
                "lifecycle": "RETAINED",
                "scope_id": epoch_id,
                "run_id": epoch_id,
                "scope_root": str(epoch_container),
                "provenance": {
                    "scope_id": epoch_id,
                    "run_id": epoch_id,
                    "scope_root": str(epoch_container),
                    "registered_by": "cleanup_work_artifacts.py",
                    "source_sha": expected_sha,
                },
            })
        for name, path, kind, purpose in (
            ("scope", scope, "artifact_registry_epoch", "retained prospective artifact registry epoch scope"),
            ("rollback", rollback_path, "artifact_registry_rollback", "retained exact pre-transition manifest rollback snapshot"),
            ("ledger", ledger_path, "artifact_registry_prospective_ledger", "current prospective artifact lifecycle baseline"),
            ("policy", policy_path, "artifact_registry_epoch_policy", "auditable prospective epoch policy"),
            ("rollback_metadata", rollback_meta_path, "artifact_registry_rollback_metadata", "rollback snapshot provenance and hash"),
        ):
            retained.append({
                "id": f"artifact-registry-epoch:{epoch_id}:{name}",
                "path": str(path),
                "kind": kind,
                "created_by": "cleanup_work_artifacts.py",
                "owner": "artifact_registry_epoch",
                "purpose": purpose,
                "created_at": effective_at,
                "bytes": dir_size_bytes(path),
                "status": "ACTIVE",
                "lifecycle": "RETAINED",
                "scope_id": epoch_id,
                "run_id": epoch_id,
                "scope_root": str(scope),
                "provenance": {"scope_id": epoch_id, "run_id": epoch_id, "scope_root": str(scope), "registered_by": "cleanup_work_artifacts.py", "source_sha": expected_sha},
            })
        next_manifest["artifacts"] = list(next_manifest.get("artifacts", [])) + retained
        next_manifest["version"] = 2
        next_manifest["schema_version"] = 2
        next_manifest["updated_at"] = utc_now()
        pending_epoch = dict(provenance)
        pending_epoch["pending_path"] = str(pending_path)
        pending_epoch["status"] = "PENDING"
        pending_epoch["no_deletion"] = True
        next_manifest["prospective_epoch"] = pending_epoch
        pending_manifest_bytes = (json.dumps(next_manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        _atomic_write_bytes(MANIFEST_PATH, pending_manifest_bytes)
        manifest_mutated = True
        active_manifest = dict(next_manifest)
        active_manifest["prospective_epoch"] = dict(provenance)
        active_manifest["prospective_epoch"]["status"] = "ACTIVE"
        active_manifest["prospective_epoch"]["no_deletion"] = True
        current_after_pending = _strict_registry_snapshot()
        if current_after_pending[2] or current_after_pending[1] != pending_manifest_bytes:
            plan["status"] = "PROVEN_BLOCKED"
            plan["ok"] = False
            plan["reasons"].append("registry_state_changed_during_transition")
            return plan
        active_manifest_bytes = (json.dumps(active_manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        _atomic_write_bytes(MANIFEST_PATH, active_manifest_bytes)
        verification = verify_prospective_epoch(_allow_pending_scope=scope)
        final = dict(plan)
        final.update(verification)
        final.update({"status": "PASS" if verification.get("ok") else "PROVEN_BLOCKED", "ok": bool(verification.get("ok")), "applied": False, "rollback": rollback, "ledger": provenance["ledger"], "counts": counts, "inventory_count": len(items), "deletions": deleted})
        if verification.get("ok"):
            pending_path.unlink()
            committed = True
            final["applied"] = True
            final["reasons"] = []
        else:
            plan.update(final)
        transaction_result = final
    except Exception as exc:
        plan["status"] = "PROVEN_BLOCKED"
        plan["ok"] = False
        plan["reasons"].append(f"transaction_failed:{type(exc).__name__}")
    finally:
        if scope_created and not committed:
            rollback_scope_allowed = True
            if manifest_mutated:
                _current_manifest, current_raw_manifest, current_manifest_errors = _strict_registry_snapshot()
                owned_transaction_state = (
                    not current_manifest_errors
                    and current_raw_manifest in (pending_manifest_bytes, active_manifest_bytes)
                )
                if owned_transaction_state:
                    try:
                        _restore_manifest(raw_manifest)
                    except Exception as exc:
                        plan["reasons"].append(f"rollback_manifest_failed:{type(exc).__name__}")
                        rollback_scope_allowed = False
                else:
                    plan["reasons"].append("rollback_manifest_compare_failed")
                    rollback_scope_allowed = False
            if rollback_scope_allowed:
                try:
                    _remove_new_epoch_scope(scope)
                except Exception as exc:
                    plan["reasons"].append(f"rollback_scope_failed:{type(exc).__name__}")
        try:
            lock.unlink()
        except FileNotFoundError:
            pass
    if transaction_result is not None:
        if not committed:
            transaction_result["reasons"] = list(plan["reasons"])
        return transaction_result
    return plan


def _persist_reconciliation(reconciled: dict, *, deleted: list[dict], unknown: list[dict]) -> None:
    from work_paths import _save_manifest

    if reconciled.get("metadata_issues") or reconciled.get("inventory_errors"):
        return
    manifest, _raw_manifest, registry_errors = _strict_registry_snapshot()
    if registry_errors or not isinstance(manifest.get("artifacts"), list):
        return
    if any(not isinstance(item, dict) for item in manifest["artifacts"]):
        return
    current = {str(item.get("id")): dict(item) for item in reconciled["entries"] if item.get("id")}
    current_by_path: dict[str, list[dict]] = {}
    for item in current.values():
        try:
            current_by_path.setdefault(_path_key(_entry_path(item)), []).append(item)
        except (KeyError, TypeError, ValueError, OSError):
            continue
    for item in unknown:
        current.setdefault(str(item["id"]), dict(item))
    for item in deleted:
        if not item.get("deleted"):
            continue
        path = _absolute_path(Path(str(item["path"])))
        existing_entries = current_by_path.get(_path_key(path), [])
        if not existing_entries:
            rel = _rel_path(path)
            existing = {
                "id": f"legacy:{rel}",
                "path": str(path),
                "kind": "legacy_disposable",
                "created_by": "cleanup_work_artifacts.py",
                "owner": "cleanup_work_artifacts.py",
                "purpose": "audited legacy artifact removed by cleanup",
                "created_at": utc_now(),
            }
            current[existing["id"]] = existing
            existing_entries = [existing]
            current_by_path[_path_key(path)] = existing_entries
        for existing in existing_entries:
            existing["lifecycle"] = "MISSING"
            existing["status"] = "MISSING"
            existing["bytes"] = int(item.get("bytes") or 0)
            existing["updated_at"] = utc_now()
            existing["deletion_provenance"] = _proof_from_deleted_record(
                item,
                entry=existing,
                deleted_by="cleanup_work_artifacts._persist_reconciliation",
                evidence_source="cleanup_reconciliation",
            )
    manifest["version"] = 2
    manifest["schema_version"] = 2
    manifest["artifacts"] = list(current.values())
    _save_manifest(manifest)


def _normalize_outcome(outcome: str | None) -> str:
    value = str(outcome or "UNKNOWN").upper().strip()
    if value not in RUN_OUTCOMES:
        raise ValueError(f"unknown cleanup outcome: {value}")
    return value


def _snapshot_delta(before: dict, after: dict) -> tuple[list[dict], list[dict], list[dict]]:
    before_items = dict(before.get("items") or {})
    after_items = dict(after.get("items") or {})
    created = [after_items[key] for key in sorted(after_items.keys() - before_items.keys())]
    deleted = [before_items[key] for key in sorted(before_items.keys() - after_items.keys())]
    modified = [
        after_items[key]
        for key in sorted(before_items.keys() & after_items.keys())
        if after_items[key].get("kind") != "directory"
        and (
            any(
                before_items[key].get(field) != after_items[key].get(field)
                for field in ("kind", "bytes", "mtime_ns")
            )
            or (
                before_items[key].get("sha256") is not None
                and after_items[key].get("sha256") is not None
                and before_items[key]["sha256"] != after_items[key]["sha256"]
            )
        )
    ]
    return created, modified, deleted


def _path_is_under(path: Path, parent: Path) -> bool:
    resolved = _absolute_path(path)
    base = _absolute_path(parent)
    return resolved == base or base in resolved.parents


def _scope_entry_for_path(
    entries: list[dict],
    path: Path,
    *,
    allow_disposable_parent: bool = True,
    index: _PathEntryIndex | None = None,
) -> dict | None:
    return (index or _PathEntryIndex(entries)).scoped_entry(
        path,
        allow_disposable_parent=allow_disposable_parent,
    )


def _unknown_ledger_entry(
    item: dict,
    *,
    scope_id: str,
    run_id: str,
    scope_root: Path,
    reason: str,
) -> dict:
    relative = str(item.get("relative_path") or _rel_path(Path(item["path"])))
    return {
        "id": f"unknown:{scope_id}:{relative}",
        "path": str(Path(item["path"]).resolve()),
        "relative_path": relative,
        "kind": item.get("kind", "unknown"),
        "created_by": "cleanup_work_artifacts.py",
        "owner": "cleanup_work_artifacts.py",
        "purpose": reason,
        "created_at": utc_now(),
        "bytes": int(item.get("bytes") or 0),
        "status": "ACTIVE",
        "lifecycle": "UNKNOWN",
        "scope_id": scope_id,
        "run_id": run_id,
        "scope_root": str(scope_root.resolve()),
        "provenance": {
            "scope_id": scope_id,
            "run_id": run_id,
            "scope_root": str(scope_root.resolve()),
            "registered_by": "cleanup_work_artifacts.py",
            "observed_relative_path": relative,
            "reason": reason,
        },
    }


def _persist_unknown_entries(entries: list[dict]) -> None:
    if not entries:
        return
    from work_paths import _save_manifest

    manifest, _raw_manifest, registry_errors = _strict_registry_snapshot()
    if registry_errors or not isinstance(manifest.get("artifacts"), list):
        return
    if any(not isinstance(item, dict) for item in manifest["artifacts"]):
        return
    current = {str(item.get("id")): dict(item) for item in manifest.get("artifacts", []) if item.get("id")}
    for entry in entries:
        current[entry["id"]] = entry
    manifest["artifacts"] = list(current.values())
    manifest["version"] = 2
    manifest["schema_version"] = 2
    _save_manifest(manifest)


def _finalize_scope_impl(
    *,
    scope_id: str,
    run_id: str,
    scope_root: Path,
    before: dict | None,
    outcome: str = "UNKNOWN",
    timeout_seconds: float | None = None,
    max_items: int | None = None,
    _budget: InventoryBudget | None = None,
) -> dict:
    """Finalize exactly one run and fail closed on unregistered changes."""

    outcome = _normalize_outcome(outcome)
    scope_root = assert_artifact_under_work(Path(scope_root), "artifact scope root")
    budget = _new_inventory_budget(
        _budget,
        timeout_seconds=timeout_seconds,
        max_items=max_items,
    )
    before_tree = dict(before or {"root": str(scope_root), "items": {}, "errors": []})
    before_size = _size_snapshot(budget=budget, inventory=before_tree)
    snapshot_hashes = any(
        "sha256" in item for item in before_tree.get("items", {}).values()
    )
    before_project_size = _project_size_snapshot(
        timeout_seconds=budget.timeout_seconds,
        max_items=budget.max_items,
    )

    run_budget = _snapshot_phase_budget(budget)
    run_tree = snapshot_tree(
        scope_root,
        budget=run_budget,
        include_hashes=snapshot_hashes,
        # Keep the before/after traversal boundary identical.  Retained
        # subtrees are represented by their root in the initial snapshot;
        # expanding them only in the final snapshot creates false
        # "unregistered" deltas for historical evidence.
        skip_retained=True,
    )
    _record_snapshot_failure(budget, run_budget)
    created, modified, externally_deleted = _snapshot_delta(before_tree, run_tree)
    # The manifest and append-only post-test history are cleanup control-plane
    # files.  Canonical child scopes may update them while the release scope is
    # running; their mtime/write deltas are not unregistered test payloads.
    ignored = {
        _path_key(MANIFEST_PATH),
        _path_key(WORK_ROOT / "cleanup_post_test.jsonl"),
    }
    reconcile_inventory = (
        run_tree
        if _absolute_path(scope_root) == _absolute_path(WORK_ROOT)
        else None
    )
    reconciled = reconcile_registry(
        persist=False,
        budget=budget,
        inventory=reconcile_inventory,
    )
    scoped_entries = [
        entry
        for entry in reconciled["entries"]
        if str(entry.get("scope_id") or "") == str(scope_id)
    ]
    scoped_index = _PathEntryIndex(
        scoped_entries,
        budget=budget,
        phase="scope_reconciliation",
    )
    unknown: list[dict] = []
    modified_outside: list[dict] = []
    retained: list[dict] = []
    protected: list[dict] = []
    errors: list[dict] = list(run_tree.get("errors") or [])

    for item in created:
        budget.check_deadline(Path(str(item.get("path") or scope_root)), phase="scope_reconciliation")
        if _path_key(Path(item["path"])) in ignored:
            continue
        if (
            Path(item["path"]).name == REGISTRY_LOCK_GUARD_NAME
            and item.get("kind") == "file"
            and int(item.get("bytes") or 0) == 0
        ):
            continue                                                    # the registry's own empty OS lock guard, created by every registration
        registered = _scope_entry_for_path(
            scoped_entries,
            Path(item["path"]),
            index=scoped_index,
        )
        if registered is None:
            unknown.append(_unknown_ledger_entry(
                item,
                scope_id=scope_id,
                run_id=run_id,
                scope_root=scope_root,
                reason="unregistered artifact created in scope",
            ))
    for item in modified:
        budget.check_deadline(Path(str(item.get("path") or scope_root)), phase="scope_reconciliation")
        if _path_key(Path(item["path"])) in ignored:
            continue
        registered = _scope_entry_for_path(
            scoped_entries,
            Path(item["path"]),
            index=scoped_index,
        )
        if registered is None:
            modified_outside.append({**item, "reason": "modified artifact outside registered scope"})
    for item in externally_deleted:
        budget.check_deadline(Path(str(item.get("path") or scope_root)), phase="scope_reconciliation")
        if _path_key(Path(item["path"])) in ignored:
            continue
        registered = _scope_entry_for_path(
            scoped_entries,
            Path(item["path"]),
            allow_disposable_parent=False,
            index=scoped_index,
        )
        if registered is None:
            errors.append({**item, "reason": "deleted artifact outside registered scope"})

    for entry in scoped_entries:
        lifecycle = str(entry.get("lifecycle") or "UNKNOWN").upper()
        try:
            path = _entry_path(entry) if entry.get("path") else None
        except (KeyError, TypeError, ValueError, OSError):
            path = None
        if lifecycle == "PROTECTED":
            protected.append(entry)
        elif lifecycle in {"RETAINED", "UNKNOWN"} and path is not None and os.path.lexists(path):
            retained.append(entry)

    if not budget.failure:
        _persist_unknown_entries(unknown)
    deleted: list[dict] = []
    cleanup_candidates = [
        entry for entry in scoped_entries
        if str(entry.get("lifecycle") or "").upper() == "DISPOSABLE"
        and entry.get("path")
        and os.path.lexists(_entry_path(entry))
    ]
    cleanup_candidates.sort(key=lambda entry: len(Path(str(entry["path"])).parts))
    keep_paths = [
        (_entry_path(entry), str(entry["id"])) for entry in reconciled["entries"]
        if str(entry.get("lifecycle") or "").upper() in {"RETAINED", "PROTECTED", "UNKNOWN"}
        and entry.get("path")
    ]
    candidate_roots: list[Path] = []
    deletion_allowed = bool(
        not budget.failure
        and reconciled.get("inventory_complete", False)
        and not _epoch_blocking_metadata_issues(reconciled)
        and not reconciled.get("inventory_errors")
    )
    # Cold MISSING history stays unresolved in the report (cleanup_failed below still counts it) but it is not an
    # ownership claim over a scoped DISPOSABLE target, so it no longer blocks that target's deletion (Owner 2026-11-23).
    if deletion_allowed:
        for entry in cleanup_candidates:
            path = _entry_path(entry)
            if any(path == root or root in path.parents for root in candidate_roots):
                continue
            keeper = next((item for item in keep_paths if (item[0] == path or path in item[0].parents) and os.path.lexists(item[0])), None)
            if keeper is not None:
                deleted.append({"path": str(path), "skipped": True, "reason": "registered_non_disposable_descendant", "blocking_id": keeper[1]})
                continue
            if safe_rmtree(
                path,
                deleted,
                reason=f"scope:{scope_id}",
                budget=budget,
                allow_registered_disposable=True,
                registered_entries=reconciled["entries"],
            ):
                candidate_roots.append(path)
    else:
        for entry in cleanup_candidates:
            retained.append(entry)
        if cleanup_candidates and not budget.failure:
            _persist_reconciliation(reconciled, deleted=[], unknown=unknown)

    if not budget.failure and reconciled.get("inventory_complete", False):
        _persist_reconciliation(reconciled, deleted=deleted, unknown=unknown)

    locked = [item for item in deleted if item.get("reason") == "locked_by_process"]
    errors.extend(
        item for item in deleted
        if item.get("skipped") and item.get("reason") not in {"keep_policy", "protected_or_outside", "locked_by_process", "registered_non_disposable_descendant", "registered_retained_or_protected_descendant"}
    )
    after_budget = _snapshot_phase_budget(budget)
    after_tree = snapshot_tree(
        scope_root,
        budget=after_budget,
        include_hashes=snapshot_hashes,
        skip_retained=True,
    )
    _record_snapshot_failure(budget, after_budget)
    after_size = _size_snapshot(budget=budget, inventory=after_tree)
    after_project_size = _project_size_snapshot(
        timeout_seconds=budget.timeout_seconds,
        max_items=budget.max_items,
    )
    deleted_roots = [
        Path(str(item["path"])).expanduser().resolve()
        for item in deleted
        if item.get("deleted") and item.get("path")
    ]
    deleted_by_root = {
        _path_key(Path(str(item["path"]))): item
        for item in deleted
        if item.get("deleted") and item.get("path")
    }
    after_entries: list[dict] = []
    for original in reconciled.get("entries", []):
        item = dict(original)
        try:
            item_path = _entry_path(item)
        except (KeyError, TypeError, ValueError, OSError):
            item_path = None
        if item_path is not None and any(
            item_path == root or root in item_path.parents for root in deleted_roots
        ):
            deleted_root = next(
                root for root in deleted_roots
                if item_path == root or root in item_path.parents
            )
            deletion_record = deleted_by_root[_path_key(deleted_root)]
            item["lifecycle"] = "MISSING"
            item["status"] = "MISSING"
            item["bytes"] = 0
            item["deletion_provenance"] = _proof_from_deleted_record(
                deletion_record,
                entry=item,
                deleted_by="cleanup_work_artifacts.finalize_scope",
                evidence_source="scoped_cleanup_finalization",
            )
        after_entries.append(item)
    reconciled_after = {
        "entries": after_entries,
        "unknown": [dict(item) for item in reconciled.get("unknown", [])],
    }
    before_metrics = None
    after_metrics = None
    if not budget.failure:
        before_metrics = _snapshot_lifecycle_metrics(before_tree, reconciled, budget=budget)
        after_metrics = _snapshot_lifecycle_metrics(after_tree, reconciled_after, budget=budget)
    if after_metrics is not None:
        after_metrics["locked_count"] = len(locked)
    scoped_after_entries = [
        item for item in after_entries
        if str(item.get("scope_id") or "") == str(scope_id)
    ]
    after_groups = _state_groups(scoped_after_entries, unknown)
    expected_missing, unexpected_missing = _split_missing(after_groups["MISSING"])
    inventory_failed = bool(
        not run_tree.get("complete", True)
        or not after_tree.get("complete", True)
        or not reconciled.get("inventory_complete", True)
        or not before_size.get("inventory", {}).get("complete", True)
        or not after_size.get("inventory", {}).get("complete", True)
    )
    cleanup_failed = bool(
        unknown
        or modified_outside
        or errors
        or locked
        or run_tree.get("errors")
        or inventory_failed
        or reconciled.get("inventory_errors")
        or reconciled.get("metadata_issues")
        or unexpected_missing
        or not before_project_size.get("complete")
        or not after_project_size.get("complete")
        or after_project_size.get("non_exempt_bytes") is None
        or not after_project_size.get("within_limit")
        or any(item.get("skipped") for item in deleted)
    )
    cleanup_ok = not cleanup_failed and all(item.get("deleted") for item in deleted if not item.get("skipped"))
    status = "PASS" if cleanup_ok else "REVIEW_REQUIRED"
    report = {
        "schema_version": 4,
        "utc": utc_now(),
        "scope_id": scope_id,
        "run_id": run_id,
        "scope_root": str(scope_root),
        "outcome": outcome,
        "status": status,
        "ok": status == "PASS",
        "before": before_size,
        "after": after_size,
        "project_size": {"before": before_project_size, "after": after_project_size},
        "before_metrics": before_metrics,
        "after_metrics": after_metrics,
        "lifecycle_metrics": {"before": before_metrics, "after": after_metrics},
        "before_inventory": _report_inventory_snapshot(before_tree),
        "run_inventory": _report_inventory_snapshot(run_tree),
        "after_inventory": _report_inventory_snapshot(after_tree),
        "created": created,
        "modified": modified_outside,
        "deleted": deleted,
        "retained": retained,
        "protected": protected,
        "unknown": unknown,
        "missing": after_groups["MISSING"],
        "expected_missing": expected_missing,
        "unexpected_missing": unexpected_missing,
        "locked": locked,
        "errors": errors,
        "metadata_issues": reconciled.get("metadata_issues") or [],
        "inventory_complete": not inventory_failed,
        "inventory": {
            "budget": budget.report(),
            "run": run_tree.get("inventory"),
            "reconcile": _report_inventory_snapshot(reconciled.get("inventory")),
            "reconcile_errors": reconciled.get("inventory_errors") or [],
            "before_size": before_size.get("inventory"),
            "after": after_tree.get("inventory"),
            "after_size": after_size.get("inventory"),
        },
        "freed_gb": human_gb(sum(int(item.get("bytes") or 0) for item in deleted if item.get("deleted"))),
        "terminal_status": outcome,
        "cleanup_status": status,
    }
    _compact_report_records(
        report,
        ("retained", "protected", "unknown", "missing", "expected_missing", "unexpected_missing"),
    )
    return report


def _terminal_finalize_report(
    *,
    scope_id: str,
    run_id: str,
    scope_root: Path,
    before: dict | None,
    outcome: str,
    budget: InventoryBudget,
    error: dict,
) -> dict:
    """Build a report without further filesystem work after finalization fails."""

    terminal_status = str(error.get("status") or "FAIL").upper()
    if terminal_status not in {"TIMEOUT", "FAIL", "START_ERROR", "CANCELLED", "UNKNOWN", "ERROR"}:
        terminal_status = "FAIL"
    if not budget.failure:
        budget.failure = {
            "status": terminal_status,
            "reason": str(error.get("reason") or "finalize_error"),
            "phase": str(error.get("phase") or "finalization"),
            "path": str(scope_root),
            "items_seen": budget.items_seen,
            "timeout_seconds": budget.timeout_seconds,
            "max_items": budget.max_items,
        }
    before_inventory = dict(before or {
        "root": str(scope_root),
        "items": {},
        "errors": [],
        "complete": False,
    })
    before_size = {
        "utc": utc_now(),
        "dev_root": str(ROOT),
        "work_root": str(WORK_ROOT),
        "dev_total_gb": None,
        "work_total_gb": None,
        "work": {
            "path": str(scope_root),
            "bytes": None,
            "gb": None,
            "children": [],
            "complete": False,
            "status": "FINALIZATION_FAILED",
            "reason": str(error.get("reason") or "finalize_error"),
        },
        "inventory": budget.report(),
    }
    return {
        "schema_version": 4,
        "utc": utc_now(),
        "scope_id": scope_id,
        "run_id": run_id,
        "scope_root": str(scope_root),
        "outcome": outcome,
        "status": "REVIEW_REQUIRED",
        "terminal_status": terminal_status,
        "ok": False,
        "before": before_size,
        "after": None,
        "before_metrics": None,
        "after_metrics": None,
        "lifecycle_metrics": {"before": None, "after": None},
        "before_inventory": _report_inventory_snapshot(before_inventory),
        "run_inventory": None,
        "after_inventory": None,
        "created": [],
        "modified": [],
        "deleted": [],
        "retained": [],
        "protected": [],
        "unknown": [],
        "missing": [],
        "locked": [],
        "errors": [dict(error)],
        "metadata_issues": [],
        "inventory_complete": False,
        "inventory": {
            "budget": budget.report(),
            "failure": dict(error),
        },
        "freed_gb": 0.0,
    }


def finalize_scope(
    *,
    scope_id: str,
    run_id: str,
    scope_root: Path,
    before: dict | None,
    outcome: str = "UNKNOWN",
    timeout_seconds: float | None = None,
    max_items: int | None = None,
) -> dict:
    """Finalize one scope and always return a terminal fail-closed report."""

    outcome = _normalize_outcome(outcome)
    scope_root = assert_artifact_under_work(Path(scope_root), "artifact scope root")
    budget = _new_inventory_budget(
        timeout_seconds=timeout_seconds,
        max_items=max_items,
    )
    try:
        return _finalize_scope_impl(
            scope_id=scope_id,
            run_id=run_id,
            scope_root=scope_root,
            before=before,
            outcome=outcome,
            _budget=budget,
        )
    except InventoryFailure as exc:
        return _terminal_finalize_report(
            scope_id=scope_id,
            run_id=run_id,
            scope_root=scope_root,
            before=before,
            outcome=outcome,
            budget=budget,
            error=dict(exc.details),
        )
    except BaseException as exc:  # noqa: BLE001
        return _terminal_finalize_report(
            scope_id=scope_id,
            run_id=run_id,
            scope_root=scope_root,
            before=before,
            outcome=outcome,
            budget=budget,
            error={
                "status": "FAIL",
                "reason": "finalize_exception",
                "phase": "finalization",
                "error": str(exc),
            },
        )


def cleanup_work(
    *,
    dry_run: bool = False,
    registered_only: bool = False,
    outcome: str = "UNKNOWN",
    scope_id: str | None = None,
    run_id: str | None = None,
    scope_root: Path | None = None,
    before: dict | None = None,
    timeout_seconds: float | None = None,
    max_items: int | None = None,
) -> dict:
    """Reconcile and clean only registered/audited DISPOSABLE artifacts.

    The dry-run branch is intentionally pure: it does not create a directory,
    report, registry entry, evidence copy or process side effect.
    """

    outcome = _normalize_outcome(outcome)
    if scope_id:
        if dry_run:
            raise ValueError("scoped cleanup dry-run is unsupported; no cleanup performed")
        return finalize_scope(
            scope_id=str(scope_id),
            run_id=str(run_id or scope_id),
            scope_root=Path(scope_root or WORK_ROOT),
            before=before,
            outcome=outcome,
            timeout_seconds=timeout_seconds,
            max_items=max_items,
        )
    budget = _new_inventory_budget(
        timeout_seconds=timeout_seconds,
        max_items=max_items,
    )
    if budget.timeout_seconds <= 0:
        try:
            budget.check(WORK_ROOT)
        except InventoryFailure as exc:
            before_inventory = {
                "root": str(WORK_ROOT),
                "items": {},
                "errors": [_inventory_error(WORK_ROOT, exc)],
                "complete": False,
                "inventory": budget.report(),
            }
    else:
        before_budget = _snapshot_phase_budget(budget)
        before_inventory = snapshot_tree(
            WORK_ROOT,
            budget=before_budget,
            include_hashes=True,
            skip_retained=True,
        )
        _record_snapshot_failure(budget, before_budget)
    before = _size_snapshot(budget=budget, inventory=before_inventory)
    before_project_size = _project_size_snapshot(
        timeout_seconds=budget.timeout_seconds,
        max_items=budget.max_items,
    )
    if not dry_run and not registered_only:
        copied = consolidate_evidence()
    else:
        copied = []
    reconcile_inventory = before_inventory
    if not dry_run and not registered_only:
        reconcile_budget = _snapshot_phase_budget(budget)
        reconcile_inventory = snapshot_tree(
            WORK_ROOT,
            budget=reconcile_budget,
            include_hashes=True,
            skip_retained=True,
        )
        _record_snapshot_failure(budget, reconcile_budget)
    reconciled = reconcile_registry(
        persist=False,
        budget=budget,
        inventory=reconcile_inventory,
    )
    plan: list[dict] = []
    blocked: list[dict] = []
    deleted: list[dict] = []
    candidate_errors: list[dict] = []
    registry_issues = list(reconciled.get("metadata_issues") or [])
    registry_issues.extend(reconciled.get("inventory_errors") or [])
    # Same rule as the scoped cleanup (Owner 2026-11-23): cold MISSING history stays REVIEW_REQUIRED in this report,
    # but it is not an ownership claim, so only the other registry/inventory issues block deleting DISPOSABLE entries.
    deletion_blocking_issues = _epoch_blocking_metadata_issues(reconciled) + list(reconciled.get("inventory_errors") or [])
    deletion_allowed = bool(
        reconciled.get("inventory_complete", False)
        and not budget.failure
        and not deletion_blocking_issues
    )
    candidates = (
        _candidate_entries(reconciled, registered_only=registered_only)
        if deletion_allowed
        else []
    )
    if registry_issues:
        blocked.extend({
            "path": issue.get("path") or str(MANIFEST_PATH),
            "reason": "registry_metadata_invalid",
            "details": issue.get("reason") or issue.get("error") or "registry reconciliation reported an issue",
        } for issue in registry_issues)
    entries_by_id = {
        str(entry.get("id")): entry
        for entry in reconciled.get("entries", [])
        if entry.get("id")
    }
    for candidate in candidates:
        path = Path(candidate["path"])
        keeper = _registered_keep_blocker(path, reconciled.get("entries", []))
        if keeper is not None:
            blocker = {
                "path": str(path),
                "id": candidate.get("id"),
                "reason": "registered_non_disposable_descendant",
                "blocking_id": keeper.get("id"),
            }
            blocked.append(blocker)
            if not dry_run:
                deleted.append({**blocker, "skipped": True})
            continue
        if dry_run:
            # Dry-run is a planning operation.  Use the registered byte
            # snapshot rather than rescanning each candidate; a stale/absent
            # value is reported as 0 and never authorizes deletion.
            candidate_bytes = int(
                entries_by_id.get(str(candidate.get("id")), {}).get("bytes") or 0
            )
        else:
            try:
                candidate_bytes = _bounded_dir_size(path, budget)
            except (InventoryFailure, OSError) as exc:
                candidate_error = _inventory_error(path, exc)
                candidate_errors.append(candidate_error)
                continue
        item = {
            "path": str(path),
            "id": candidate.get("id"),
            "bytes": candidate_bytes,
            "reason": candidate.get("reason"),
        }
        if dry_run:
            plan.append({**item, "action": "DELETE"})
        else:
            safe_rmtree(
                path,
                deleted,
                reason=str(candidate.get("reason") or "disposable"),
                budget=budget,
                allow_registered_disposable=True,
                registered_entries=reconciled.get("entries", []),
            )

    if dry_run:
        after = before
        before_metrics = (
            None
            if budget.failure
            else _snapshot_lifecycle_metrics(before_inventory, reconciled, budget=budget)
        )
        groups = _state_groups(reconciled["entries"], reconciled["unknown"])
        expected_missing, unexpected_missing = _split_missing(groups["MISSING"])
        unresolved = groups["UNKNOWN"] + unexpected_missing + groups["STALE"] + (reconciled.get("metadata_issues") or [])
        inventory_failed = bool(
            not before.get("inventory", {}).get("complete", True)
            or not reconciled.get("inventory_complete", True)
            or budget.failure
            or candidate_errors
        )
        dry_run_status = "PASS" if not (
            unresolved or inventory_failed or blocked
            or not before_project_size.get("complete")
            or not before_project_size.get("within_limit")
        ) else "REVIEW_REQUIRED"
        result = {
            "schema_version": 3,
            "utc": utc_now(),
            "dry_run": True,
            "registered_only": registered_only,
            "outcome": outcome,
            "ok": dry_run_status == "PASS",
            "status": dry_run_status,
            "cleanup_status": dry_run_status,
            "terminal_status": outcome,
            "before": before,
            "after": None,
            "before_metrics": before_metrics,
            "after_metrics": None,
            "lifecycle_metrics": {
                "before": before_metrics,
                "after": None,
            },
            "freed_gb": 0.0,
            "deleted": [],
            "blocked": blocked,
            "would_delete": plan,
            "retained": groups["RETAINED"],
            "protected": groups["PROTECTED"],
            "unknown": groups["UNKNOWN"],
            "missing": groups["MISSING"],
            "expected_missing": expected_missing,
            "unexpected_missing": unexpected_missing,
            "locked": [],
            "errors": candidate_errors,
            "inventory_complete": not inventory_failed,
            "inventory": {
                "budget": budget.report(),
                "before_size": before.get("inventory"),
                "reconcile": _report_inventory_snapshot(reconciled.get("inventory")),
                "reconcile_errors": reconciled.get("inventory_errors") or [],
                "candidate_errors": candidate_errors,
            },
            "evidence_copied": [],
            "project_size": {"before": before_project_size, "after": None},
        }
        _compact_report_records(
            result,
            ("retained", "protected", "unknown", "missing", "expected_missing", "unexpected_missing", "blocked"),
        )
        return result

    if not budget.failure:
        _persist_reconciliation(
            reconciled,
            deleted=deleted,
            unknown=[] if registered_only else reconciled["unknown"],
        )
    after_budget = _snapshot_phase_budget(budget)
    after_inventory = snapshot_tree(
        WORK_ROOT,
        budget=after_budget,
        include_hashes=True,
        skip_retained=True,
    )
    _record_snapshot_failure(budget, after_budget)
    after = _size_snapshot(budget=budget, inventory=after_inventory)
    after_project_size = _project_size_snapshot(
        timeout_seconds=budget.timeout_seconds,
        max_items=budget.max_items,
    )
    freed = sum(int(item.get("bytes") or 0) for item in deleted if item.get("deleted"))
    locked = [item for item in deleted if item.get("reason") == "locked_by_process"]
    errors = [
        item for item in deleted
        if item.get("skipped") and item.get("reason") not in {
            "keep_policy",
            "protected_or_outside",
            "registered_non_disposable_descendant",
            "registered_retained_or_protected_descendant",
        }
    ]
    refreshed = reconcile_registry(
        persist=False,
        budget=budget,
        inventory=after_inventory,
    )
    groups = _state_groups(refreshed["entries"], refreshed["unknown"])
    expected_missing, unexpected_missing = _split_missing(groups["MISSING"])
    unresolved = groups["UNKNOWN"] + unexpected_missing + groups["STALE"] + (refreshed.get("metadata_issues") or [])
    inventory_failed = bool(
        not before.get("inventory", {}).get("complete", True)
        or not after.get("inventory", {}).get("complete", True)
        or not refreshed.get("inventory_complete", True)
        or budget.failure
        or candidate_errors
        or blocked
        or any(item.get("skipped") for item in deleted)
        or not before_project_size.get("complete")
        or not after_project_size.get("complete")
        or not after_project_size.get("within_limit")
    )
    before_metrics = None
    after_metrics = None
    if not budget.failure:
        before_metrics = _snapshot_lifecycle_metrics(before_inventory, reconciled, budget=budget)
        after_metrics = _snapshot_lifecycle_metrics(after_inventory, refreshed, budget=budget)
        after_metrics["locked_count"] = len(locked)
    result = {
        "schema_version": 3,
        "utc": utc_now(),
        "dry_run": False,
        "ok": not bool(unresolved or locked or errors or inventory_failed),
        "status": "PASS" if not (unresolved or locked or errors or inventory_failed) else "REVIEW_REQUIRED",
        "cleanup_status": "PASS" if not (unresolved or locked or errors or inventory_failed) else "REVIEW_REQUIRED",
        "terminal_status": outcome,
        "before": before,
        "after": after,
        "before_metrics": before_metrics,
        "after_metrics": after_metrics,
        "lifecycle_metrics": {
            "before": before_metrics,
            "after": after_metrics,
        },
        "freed_gb": human_gb(freed),
        "deleted": deleted,
        "blocked": blocked,
        "would_delete": [],
        "retained": groups["RETAINED"],
        "protected": groups["PROTECTED"],
        "unknown": groups["UNKNOWN"],
        "missing": groups["MISSING"],
        "expected_missing": expected_missing,
        "unexpected_missing": unexpected_missing,
        "locked": locked,
        "errors": errors,
        "inventory_complete": not inventory_failed,
        "inventory": {
            "budget": budget.report(),
            "before_size": before.get("inventory"),
            "after_size": after.get("inventory"),
            "reconcile": _report_inventory_snapshot(refreshed.get("inventory")),
            "reconcile_errors": refreshed.get("inventory_errors") or [],
            "candidate_errors": candidate_errors,
        },
        "registered_only": registered_only,
        "outcome": outcome,
        "evidence_copied": copied,
        "project_size": {"before": before_project_size, "after": after_project_size},
    }
    _compact_report_records(
        result,
        ("retained", "protected", "unknown", "missing", "expected_missing", "unexpected_missing", "blocked"),
    )
    if not registered_only:
        write_size_report(WORK_ROOT / "size_report_before_cleanup.json")
        write_size_report(WORK_ROOT / "size_report_after_cleanup.json")
        CLEANUP_MANIFEST.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        # The report is retained evidence and is separate from the registry.
        from work_paths import register_artifact

        register_artifact(
            artifact_id="cleanup_manifest",
            path=CLEANUP_MANIFEST,
            kind="cleanup_report",
            created_by="cleanup_work_artifacts.py",
            owner="cleanup_work_artifacts.py",
            purpose="Current cleanup report with before/after and lifecycle decisions",
            lifecycle="RETAINED",
        )
    return result


def cleanup_after_test(
    paths: list[Path] | list[str],
    *,
    reason: str = "post_test_tmp",
    outcome: str = "UNKNOWN",
    scope_id: str | None = None,
    run_id: str | None = None,
    disposable_paths: list[Path] | list[str] | None = None,
) -> dict:
    """Apply lifecycle semantics; explicitly disposable game copies always delete."""

    from work_paths import (
        _load_manifest,
        lifecycle_for_entry,
        mark_artifacts_missing_under,
        register_artifact,
        set_artifact_status,
    )

    outcome = _normalize_outcome(outcome)
    disposable_targets = {_absolute_path(Path(raw).expanduser()) for raw in disposable_paths or []}
    seen_paths: set[Path] = set()
    ambient = ambient_scope()
    scope_id = str(scope_id or ambient["scope_id"])
    if scope_id == "legacy":
        scope_id = new_scope_id("post-test")
    run_id = str(run_id or ambient["run_id"])
    if run_id == "legacy":
        run_id = scope_id
    before_project_size = _project_size_snapshot()
    deleted: list[dict] = []
    retained: list[dict] = []
    errors: list[dict] = []
    for raw in paths:
        path = _absolute_path(Path(raw).expanduser())
        seen_paths.add(path)
        if not path_under_work(path):
            errors.append({"path": str(path), "reason": "outside_work"})
            continue
        if path == E2E_GAME_COPY.resolve() or E2E_GAME_COPY.resolve() in path.parents:
            errors.append({"path": str(path), "reason": "protected_game_copy"})
            continue
        always_dispose = path in disposable_targets
        if always_dispose:
            exact_game_copy = False
            for entry in _load_manifest().get("artifacts", []):
                if not isinstance(entry, dict):
                    continue
                try:
                    entry_path = _entry_path(entry)
                except (KeyError, TypeError, ValueError, OSError):
                    continue
                if (
                    entry_path == path
                    and lifecycle_for_entry(entry) == "DISPOSABLE"
                    and str(entry.get("kind") or "") == "test_game_copy"
                    and str(entry.get("owner") or "").strip()
                    and str(entry.get("purpose") or "").strip()
                ):
                    exact_game_copy = True
                    break
            if not exact_game_copy:
                errors.append({"path": str(path), "reason": "game_copy_not_registered_disposable"})
                continue
        artifact_id = f"run:{scope_id}:{_rel_path(path)}"
        if outcome != "UNKNOWN" or always_dispose:
            register_artifact(
                artifact_id=artifact_id,
                path=path,
                kind="test_game_copy" if always_dispose else "test_output",
                created_by=reason,
                owner=reason,
                purpose=reason,
                lifecycle="DISPOSABLE",
                scope_id=scope_id,
                run_id=run_id,
            )
            proof = None
            if os.path.lexists(path):
                deletion_start = len(deleted)
                safe_rmtree(path, deleted, reason=reason, allow_registered_disposable=True)
                path_key = _path_key(path)
                own_deletion = next(
                    (
                        item for item in deleted[deletion_start:]
                        if item.get("deleted") and item.get("path")
                        and _path_key(Path(str(item["path"]))) == path_key
                    ),
                    None,
                )
                if own_deletion is not None:
                    proof = _proof_from_deleted_record(
                        own_deletion,
                        deleted_by="cleanup_after_test",
                        evidence_source="cleanup_after_test",
                    )
                else:
                    failure = deleted[deletion_start:] or [{"reason": "deletion_not_confirmed"}]
                    errors.append({
                        "path": str(path),
                        "reason": "disposable_deletion_not_proven",
                        "details": failure[0],
                        "path_absent_after_attempt": not os.path.lexists(path),
                    })
                    # Disappearance after a failed attempt is a race, not
                    # proof that this cleanup invocation deleted the path.
                    continue
            else:
                proof = make_deletion_provenance(
                    path=path,
                    reason=reason,
                    deleted_by="cleanup_after_test",
                    evidence_source="owner_confirmed_absent_after_cleanup",
                    scope_id=scope_id,
                    run_id=run_id,
                    scope_root=WORK_ROOT,
                    deletion_result="already_absent",
                )
                set_artifact_status(
                    artifact_id,
                    "MISSING",
                    lifecycle="MISSING",
                    purpose=reason,
                    deletion_provenance=proof,
                )
            set_artifact_status(
                artifact_id,
                "MISSING",
                lifecycle="MISSING",
                purpose=reason,
                deletion_provenance=proof,
            )
            if proof is not None and not os.path.lexists(path):
                mark_artifacts_missing_under(path, purpose=reason, deletion_provenance=proof)
        else:
            lifecycle = "UNKNOWN" if outcome == "UNKNOWN" else "RETAINED"
            register_artifact(
                artifact_id=artifact_id,
                path=path,
                kind="test_evidence",
                created_by=reason,
                owner=reason,
                purpose=reason,
                lifecycle=lifecycle,
                scope_id=scope_id,
                run_id=run_id,
            )
            retained.append({"path": str(path), "lifecycle": lifecycle})
    for path in disposable_targets - seen_paths:
        errors.append({"path": str(path), "reason": "game_copy_not_in_cleanup_paths"})
    freed = sum(int(item.get("bytes") or 0) for item in deleted if item.get("deleted"))
    after_project_size = _project_size_snapshot()
    locked = [item for item in deleted if item.get("reason") == "locked_by_process"]
    cleanup_ok = (
        not errors
        and not any(item.get("skipped") for item in deleted)
        and before_project_size.get("complete")
        and after_project_size.get("complete")
        and after_project_size.get("within_limit")
    )
    doc = {
        "schema_version": 2,
        "utc": utc_now(),
        "reason": reason,
        "outcome": outcome,
        "ok": cleanup_ok,
        "cleanup_status": "PASS" if cleanup_ok else "REVIEW_REQUIRED",
        "terminal_status": outcome,
        "project_size": {"before": before_project_size, "after": after_project_size},
        "deleted": deleted,
        "locked": locked,
        "retained": retained,
        "errors": errors,
        "freed_gb": human_gb(freed),
    }
    # The small history is itself registered retained evidence.
    ensure_work_root()
    hist_path = WORK_ROOT / "cleanup_post_test.jsonl"
    history_id = _stable_path_artifact_id("cleanup_post_test_history", hist_path)
    register_artifact(
        artifact_id=history_id,
        path=hist_path,
        kind="cleanup_history",
        created_by="cleanup_work_artifacts.py",
        owner="cleanup_work_artifacts.py",
        purpose="append-only post-test cleanup history",
        lifecycle="RETAINED",
        scope_id=scope_id,
        run_id=run_id,
    )
    with hist_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(doc, ensure_ascii=False) + "\n")
    return doc


def _escape_unencodable_console_output() -> None:
    """Keep JSON reports printable on legacy code-page consoles.

    Provenance may contain non-ASCII Owner statements; an unencodable
    character must not turn a completed operation into a crash after it ran.
    """

    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="backslashreplace")
        except (AttributeError, ValueError):
            pass


def main() -> int:
    _escape_unencodable_console_output()
    ap = argparse.ArgumentParser(description="Safe cleanup of TEST_RUN")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument("--registered-only", action="store_true", help="Clean only registered DISPOSABLE artifacts")
    ap.add_argument("--outcome", choices=tuple(sorted(RUN_OUTCOMES)), default="UNKNOWN")
    ap.add_argument("--scope-id", default=None)
    ap.add_argument("--run-id", default=None)
    ap.add_argument("--scope-root", type=Path, default=None)
    ap.add_argument("--before", type=Path, default=None, help="JSON recursive snapshot captured before a scoped run")
    ap.add_argument(
        "--inventory-timeout-seconds",
        type=float,
        default=DEFAULT_INVENTORY_TIMEOUT_SECONDS,
        help="Maximum wall-clock time for one cleanup inventory (fail-closed)",
    )
    ap.add_argument(
        "--inventory-max-items",
        type=int,
        default=DEFAULT_INVENTORY_MAX_ITEMS,
        help="Maximum filesystem entries inspected by one cleanup inventory (fail-closed)",
    )
    ap.add_argument("--snapshot", action="store_true", help="Write a recursive snapshot to --output")
    migration = ap.add_mutually_exclusive_group()
    migration.add_argument(
        "--migrate-registry",
        action="store_true",
        help="Read-only registry migration plan; archive metadata is not applied",
    )
    migration.add_argument(
        "--apply-migration",
        action="store_true",
        help="Apply registry migration metadata without deleting physical files",
    )
    provenance = ap.add_mutually_exclusive_group()
    provenance.add_argument(
        "--backfill-missing-provenance",
        action="store_true",
        help="Read-only plan to attach primary deletion evidence to MISSING records",
    )
    provenance.add_argument(
        "--apply-missing-provenance",
        action="store_true",
        help="Attach primary deletion evidence without archiving historical records",
    )
    epoch = ap.add_mutually_exclusive_group()
    epoch.add_argument("--prospective-epoch-plan", action="store_true", help="Read-only prospective epoch plan")
    epoch.add_argument("--apply-prospective-epoch", action="store_true", help="Apply one no-delete prospective epoch")
    epoch.add_argument("--prospective-epoch-transition-plan", action="store_true", help="Read-only plan for the Owner-authorized Release 0.1.5 epoch transition")
    epoch.add_argument("--apply-prospective-epoch-transition", action="store_true", help="Apply the explicit no-delete Release 0.1.5 epoch transition")
    epoch.add_argument("--prospective-epoch-rebaseline-plan", action="store_true", help="Read-only plan for a single-use Owner-authorized no-delete epoch rebaseline (Release 0.1.5 or 0.1.13)")
    epoch.add_argument("--apply-prospective-epoch-rebaseline", action="store_true", help="Apply a single-use explicit no-delete epoch rebaseline (Release 0.1.5 or 0.1.13)")
    epoch.add_argument("--verify-prospective-epoch", action="store_true", help="Verify the active prospective epoch")
    ap.add_argument("--epoch-id", default=None)
    ap.add_argument("--source-sha", default=None)
    ap.add_argument("--transition-from-epoch-id", default=None)
    ap.add_argument("--expected-manifest-sha256", default=None)
    ap.add_argument("--owner-transition-authorization", default=None)
    ap.add_argument("--rebaseline-from-epoch-id", default=None)
    ap.add_argument("--owner-rebaseline-authorization-id", default=None)
    ap.add_argument("--owner-rebaseline-authorization", default=None)
    ap.add_argument("--release-task-id", choices=(RELEASE_TASK_BUDGET_ID, RELEASE_TASK_016_BUDGET_ID, RELEASE_TASK_017_BUDGET_ID, RELEASE_TASK_018_BUDGET_ID, RELEASE_TASK_019_BUDGET_ID, RELEASE_TASK_010_BUDGET_ID, RELEASE_TASK_011_BUDGET_ID, RELEASE_TASK_012_BUDGET_ID, RELEASE_TASK_013_BUDGET_ID, RELEASE_TASK_014_BUDGET_ID, RELEASE_TASK_015_BUDGET_ID, DEV_RESOURCES_TASK_ID, RELEASE_TASK_0116_BUDGET_ID, RELEASE_TASK_0117_BUDGET_ID, RELEASE_TASK_0118_BUDGET_ID, RELEASE_TASK_0119_BUDGET_ID, RELEASE_TASK_0120_BUDGET_ID, RELEASE_TASK_0121_BUDGET_ID, RELEASE_TASK_0122_BUDGET_ID, RELEASE_TASK_0123_BUDGET_ID, RELEASE_TASK_0124_BUDGET_ID, RELEASE_TASK_0125_BUDGET_ID, RELEASE_TASK_0126_BUDGET_ID, RELEASE_TASK_0127_BUDGET_ID, RELEASE_TASK_0128_BUDGET_ID, RELEASE_TASK_0129_BUDGET_ID, RELEASE_TASK_0130_BUDGET_ID, RELEASE_TASK_0131_BUDGET_ID, RELEASE_TASK_0132_BUDGET_ID, RELEASE_TASK_0133_BUDGET_ID, RELEASE_TASK_0134_BUDGET_ID, RELEASE_TASK_0135_BUDGET_ID, RELEASE_TASK_0136_BUDGET_ID, RELEASE_TASK_0137_BUDGET_ID, RELEASE_TASK_0138_BUDGET_ID, RELEASE_TASK_0139_BUDGET_ID, RELEASE_TASK_0140_BUDGET_ID, RELEASE_TASK_0141_BUDGET_ID, RELEASE_TASK_0142_BUDGET_ID, RELEASE_TASK_0143_BUDGET_ID, RELEASE_TASK_0144_BUDGET_ID, RELEASE_TASK_0145_BUDGET_ID, RELEASE_TASK_0146_BUDGET_ID, RELEASE_TASK_0147_BUDGET_ID, RELEASE_TASK_0148_BUDGET_ID, RELEASE_TASK_0149_BUDGET_ID, RELEASE_TASK_0150_BUDGET_ID, RELEASE_TASK_0151_BUDGET_ID), default=None)
    ap.add_argument("--register-release-task-scope", action="store_true")
    ap.add_argument("--recover-release-task-scope", action="store_true", help="explicit one-shot CAS recovery of a consumed release-0.1.17 scope (needs --expected-manifest-sha256 and --owner-scope-recovery-authorization)")
    ap.add_argument("--owner-scope-recovery-authorization", default=None)
    ap.add_argument(
        "--owner-reset-authorization",
        default=None,
        help="Explicit Owner authorization statement required when the preserved incident registry is missing",
    )
    ap.add_argument(
        "--fresh-public-clone",
        action="store_true",
        help="Initialize only current checkout evidence when private historical incident evidence is absent; no history is restored or claimed",
    )
    ap.add_argument("--register-path", action="append", default=[], help="Register one runner artifact")
    ap.add_argument("--owner", default="cleanup caller")
    ap.add_argument("--purpose", default="registered cleanup-run artifact")
    ap.add_argument("--lifecycle", choices=("PROTECTED", "RETAINED", "DISPOSABLE", "UNKNOWN"), default="RETAINED")
    ap.add_argument("--output", type=Path, default=None, help="Optional report path; dry-run output must be outside _work")
    args = ap.parse_args()
    if args.release_task_id:
        os.environ["VNTEXT_RELEASE_TASK_ID"] = args.release_task_id
    if args.recover_release_task_scope:
        result = recover_release_task_scope(args.expected_manifest_sha256, args.owner_scope_recovery_authorization)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ok") else 1
    if args.register_release_task_scope:
        result = register_release_task_scope()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ok") else 1
    if args.dry_run and args.scope_id:
        print("--dry-run with --scope-id is unsupported; no cleanup performed", file=sys.stderr)
        return 2
    if (
        args.prospective_epoch_plan
        or args.apply_prospective_epoch
        or args.prospective_epoch_transition_plan
        or args.apply_prospective_epoch_transition
        or args.prospective_epoch_rebaseline_plan
        or args.apply_prospective_epoch_rebaseline
        or args.verify_prospective_epoch
    ):
        if args.verify_prospective_epoch:
            result = verify_prospective_epoch()
        else:
            transition_mode = args.prospective_epoch_transition_plan or args.apply_prospective_epoch_transition
            rebaseline_mode = args.prospective_epoch_rebaseline_plan or args.apply_prospective_epoch_rebaseline
            if (transition_mode or rebaseline_mode) and not all(
                (
                    args.epoch_id,
                    args.source_sha,
                    args.expected_manifest_sha256,
                    args.release_task_id,
                    (args.rebaseline_from_epoch_id if rebaseline_mode else args.transition_from_epoch_id),
                    (args.owner_rebaseline_authorization_id if rebaseline_mode else args.owner_transition_authorization),
                    (args.owner_rebaseline_authorization if rebaseline_mode else True),
                )
            ):
                print("epoch transition requires target epoch/source, expected active epoch/manifest hash, Owner authorization, and Release task ID (rebaseline uses its explicit authorization fields)", file=sys.stderr)
                return 2
            result = activate_prospective_epoch(
                dry_run=not (args.apply_prospective_epoch or args.apply_prospective_epoch_transition or args.apply_prospective_epoch_rebaseline),
                epoch_id=args.epoch_id,
                source_sha=args.source_sha,
                owner_reset_authorization=args.owner_reset_authorization,
                fresh_public_clone=args.fresh_public_clone,
                release_task_id=args.release_task_id,
                transition_from_epoch_id=args.transition_from_epoch_id if transition_mode else None,
                expected_manifest_sha256=args.expected_manifest_sha256 if (transition_mode or rebaseline_mode) else None,
                owner_transition_authorization=args.owner_transition_authorization if transition_mode else None,
                rebaseline_from_epoch_id=args.rebaseline_from_epoch_id if rebaseline_mode else None,
                owner_rebaseline_authorization_id=args.owner_rebaseline_authorization_id if rebaseline_mode else None,
                owner_rebaseline_authorization=args.owner_rebaseline_authorization if rebaseline_mode else None,
                timeout_seconds=args.inventory_timeout_seconds,
                max_items=args.inventory_max_items,
            )
        if args.output:
            target = args.output.expanduser().resolve()
            apply_epoch = args.apply_prospective_epoch or args.apply_prospective_epoch_transition or args.apply_prospective_epoch_rebaseline
            if path_under_work(target) and not apply_epoch:
                print("--output for a read-only prospective epoch command must be outside _work", file=sys.stderr)
                return 2
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ok") else 1
    if args.migrate_registry or args.apply_migration:
        result = migrate_registry(dry_run=not args.apply_migration)
        if args.output:
            target = args.output.expanduser().resolve()
            if args.migrate_registry and path_under_work(target):
                print("--output for --migrate-registry must be outside _work", file=sys.stderr)
                return 2
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["ok"] else 1
    if args.backfill_missing_provenance or args.apply_missing_provenance:
        result = backfill_missing_deletion_provenance(
            dry_run=not args.apply_missing_provenance,
        )
        if args.output:
            target = args.output.expanduser().resolve()
            if args.backfill_missing_provenance and path_under_work(target):
                print("--output for --backfill-missing-provenance must be outside _work", file=sys.stderr)
                return 2
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["ok"] else 1
    if args.dry_run and (args.register_path or args.snapshot):
        print("--register-path/--snapshot cannot be combined with --dry-run", file=sys.stderr)
        return 2
    if args.register_path:
        if not args.scope_id:
            print("--register-path requires --scope-id", file=sys.stderr)
            return 2
        for raw_path in args.register_path:
            target = Path(raw_path).expanduser().resolve()
            register_artifact(
                artifact_id=f"cli:{args.scope_id}:{_rel_path(target)}",
                path=target,
                kind="runner_artifact",
                created_by="cleanup_work_artifacts.py",
                owner=args.owner,
                purpose=args.purpose,
                lifecycle=args.lifecycle,
                scope_id=args.scope_id,
                run_id=args.run_id or args.scope_id,
                scope_root=args.scope_root or WORK_ROOT,
            )
        if not args.snapshot and not args.output:
            return 0
    if args.snapshot:
        if not args.output:
            print("--snapshot requires --output", file=sys.stderr)
            return 2
        target = args.output.expanduser().resolve()
        if path_under_work(target) and not args.scope_id:
            print("--snapshot output under _work requires --scope-id", file=sys.stderr)
            return 2
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(
                snapshot_tree(
                    args.scope_root or WORK_ROOT,
                    budget=InventoryBudget(
                        timeout_seconds=args.inventory_timeout_seconds,
                        max_items=args.inventory_max_items,
                    ),
                    include_hashes=False,
                    skip_retained=True,
                ),
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        if args.scope_id and path_under_work(target):
            register_artifact(
                artifact_id=f"cli:{args.scope_id}:{_rel_path(target)}",
                path=target,
                kind="runner_artifact",
                created_by="cleanup_work_artifacts.py",
                owner=args.owner,
                purpose=args.purpose,
                lifecycle=args.lifecycle,
                scope_id=args.scope_id,
                run_id=args.run_id or args.scope_id,
                scope_root=args.scope_root or WORK_ROOT,
            )
        snapshot = json.loads(target.read_text(encoding="utf-8"))
        return 0 if snapshot.get("complete", False) else 1
    if args.report_only:
        rep = _size_snapshot()
        print(json.dumps({"dev_gb": rep["dev_total_gb"], "work_gb": rep["work_total_gb"]}, indent=2))
        return 0
    before = None
    if args.before:
        before = json.loads(args.before.expanduser().resolve().read_text(encoding="utf-8"))
    try:
        result = cleanup_work(
            dry_run=args.dry_run,
            registered_only=args.registered_only,
            outcome=args.outcome,
            scope_id=args.scope_id,
            run_id=args.run_id,
            scope_root=args.scope_root,
            before=before,
            timeout_seconds=args.inventory_timeout_seconds,
            max_items=args.inventory_max_items,
        )
    except BaseException as exc:  # noqa: BLE001
        # A cleanup tool must still provide a terminal, machine-readable
        # fail-closed result if an unexpected filesystem/runtime error escapes
        # the bounded helpers.  In particular, never turn this into PASS or
        # attempt a best-effort deletion.
        result = {
            "schema_version": 3,
            "utc": utc_now(),
            "dry_run": bool(args.dry_run),
            "registered_only": bool(args.registered_only),
            "outcome": args.outcome,
            "status": "REVIEW_REQUIRED",
            "terminal_status": "FAIL",
            "ok": False,
            "before": {"work_total_gb": None},
            "after": None,
            "freed_gb": 0.0,
            "deleted": [],
            "blocked": [],
            "would_delete": [],
            "retained": [],
            "protected": [],
            "unknown": [],
            "missing": [],
            "locked": [],
            "errors": [{"reason": "cleanup_exception", "error": str(exc)}],
            "inventory_complete": False,
            "inventory": {
                "budget": {
                    "complete": False,
                    "status": "ERROR",
                    "reason": "cleanup_exception",
                    "error": str(exc),
                }
            },
            "evidence_copied": [],
        }
    if args.output:
        target = args.output.expanduser().resolve()
        if args.dry_run and path_under_work(target):
            print("--output for --dry-run must be outside _work", file=sys.stderr)
            return 2
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if args.scope_id and path_under_work(target):
            register_artifact(
                artifact_id=f"cli:{args.scope_id}:{_rel_path(target)}",
                path=target,
                kind="runner_artifact",
                created_by="cleanup_work_artifacts.py",
                owner=args.owner,
                purpose=args.purpose,
                lifecycle="RETAINED",
                scope_id=args.scope_id,
                run_id=args.run_id or args.scope_id,
                scope_root=args.scope_root or WORK_ROOT,
            )
    print(json.dumps({
        "dry_run": result.get("dry_run", False),
        "status": result["status"],
        "terminal_status": result.get("terminal_status") or result["status"],
        "ok": result["ok"],
        "before_work_gb": result["before"]["work_total_gb"],
        "after_work_gb": result.get("after", {}).get("work_total_gb") if result.get("after") else None,
        "freed_gb": result.get("freed_gb"),
        "deleted_count": len(result.get("deleted") or []),
        "would_delete_count": len(result.get("would_delete") or []),
        "would_delete_sample": [
            {"path": item.get("path"), "bytes": item.get("bytes")}
            for item in (result.get("would_delete") or [])[:20]
        ],
        "blocked_count": len(result.get("blocked") or []),
        "blocked_sample": [
            {"path": item.get("path"), "reason": item.get("reason"), "blocking_id": item.get("blocking_id")}
            for item in (result.get("blocked") or [])[:20]
        ],
        "unknown_count": len(result.get("unknown") or []),
        "missing_count": len(result.get("missing") or []),
        "expected_missing_count": len(result.get("expected_missing") or []),
        "unexpected_missing_count": len(result.get("unexpected_missing") or []),
        "locked_count": len(result.get("locked") or []),
        "inventory_complete": result.get("inventory_complete", False),
        "inventory_status": result.get("inventory", {}).get("budget", {}).get("status"),
        "inventory_reason": result.get("inventory", {}).get("budget", {}).get("reason"),
    }, indent=2), flush=True)
    return 0 if result["ok"] else 1



def _running_executables() -> list[str]:
    """Lower-case executable paths of every running process (one query per batch); raises when the probe itself fails."""

    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath } | ForEach-Object { $_.ExecutablePath }"],
        capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120, check=False,
    )
    if result.returncode != 0:
        raise OSError("running-process probe failed")
    return [line.strip().lower() for line in result.stdout.splitlines() if line.strip()]


def dispose_stale_batch(
    paths,
    *,
    reason: str,
    scope_id: str,
    plan: dict,
    protected_files=(),
    protected_trees=(),
    allowed_roots=None,
) -> dict:
    """Owner stale-artifact cleanup as ONE transaction: reviewed plan -> classify -> one CAS registry write -> one disposal -> readback -> protected proof.

    ``plan`` is the reviewed record per target: ``{str(path): {"ownership_proof": <text>, "consumer_closed": True, "reclassify": "all_under_target" | [record ids]}}``.
    A target without a plan entry, without an ownership proof or with a still-open consumer is refused.  RETAINED/UNKNOWN records beneath a
    target are reclassified only when its plan entry says so (explicit ids, or ``all_under_target``); a PROTECTED record, a link/junction, an
    absolute-path/root violation, epoch history/registry, protected data or a running executable (file or directory target) refuses THAT target only.
    The registry write carries the sha256 of the bytes the classification was computed from: any competing change refuses the whole write and nothing is disposed.
    ``protected_files``/``protected_trees`` are hashed before and after; a difference fails the result.
    """

    roots = [Path(r).resolve() for r in (allowed_roots or [ROOT / "RELEASE_RUN", ROOT / "DEV_RUN", ROOT / "TEST_RUN"])]
    history = _prospective_epoch_root().resolve()
    manifest_file = MANIFEST_PATH.resolve()

    def scope_root_for(path: Path) -> str:
        for root in roots:
            if root == path or root in path.parents:
                return str(root)
        return str(ROOT)

    def protected_snapshot() -> dict:
        found: dict[str, str] = {}
        for item in protected_files:
            item = Path(item)
            if item.is_file():
                found[str(item)] = _sha256_uncached(item)
        for tree in protected_trees:
            for current, _dirs, files in os.walk(tree):
                for name in files:
                    member = Path(current) / name
                    found[str(member)] = _sha256_uncached(member)
        return found

    protected_keys = {str(Path(p)).lower() for p in protected_files}
    protected_roots = [str(Path(t)).lower() for t in protected_trees]
    try:
        running = _running_executables()
        probe_failed = False
    except (OSError, subprocess.SubprocessError):
        running, probe_failed = [], True
    refused: list[dict] = []
    eligible: list[Path] = []
    for raw in paths:
        target = Path(raw)
        why = None
        try:
            resolved = target.resolve()
        except OSError:
            resolved = None
        entry = (plan or {}).get(str(raw))
        if not target.is_absolute() or resolved is None or resolved != target:
            why = "target_not_absolute_resolved"
        elif not any(root in resolved.parents for root in roots):
            why = "outside_allowed_roots"
        elif resolved == history or history in resolved.parents or resolved == manifest_file or resolved in manifest_file.parents:
            why = "epoch_history_or_registry"
        elif is_protected_path(resolved):
            why = "protected_path"
        elif not resolved.exists():
            why = "absent"
        elif not isinstance(entry, dict) or not str(entry.get("ownership_proof") or "").strip() or entry.get("consumer_closed") is not True:
            why = "unreviewed_target"
        elif probe_failed:
            why = "consumer_probe_failed"
        else:
            low = str(resolved).lower()
            if any(k == low or k.startswith(low + os.sep) for k in protected_keys) or any(
                r == low or r.startswith(low + os.sep) or low.startswith(r + os.sep) for r in protected_roots
            ):
                why = "contains_protected_data"
            elif any(exe == low or exe.startswith(low + os.sep) for exe in running) or (resolved.is_dir() and processes_using(resolved)):
                why = "active_consumer"
            else:
                for current, dirs, files in os.walk(resolved, followlinks=False):
                    if any(os.lstat(Path(current) / n).st_file_attributes & 0x400 for n in dirs + files):
                        why = "link_or_junction_inside"
                        break
        if why:
            refused.append({"path": str(target), "reason": why})
        else:
            eligible.append(resolved)
    result: dict = {"ok": False, "disposed": [], "refused": refused, "reasons": []}
    before = protected_snapshot()
    if eligible:
        raw_registry = MANIFEST_PATH.read_bytes() if MANIFEST_PATH.is_file() else b""
        digest = hashlib.sha256(raw_registry).hexdigest()
        document = json.loads(raw_registry.decode("utf-8")) if raw_registry else {"artifacts": []}
        upserts: dict[str, dict] = {}
        accepted: list[Path] = []
        for target in eligible:
            low_target = str(target).lower()
            review = plan[str(target)]
            allowed = review.get("reclassify")
            problem = None
            local: dict[str, dict] = {}
            has_exact = False
            for entry in document.get("artifacts", []):
                entry_path = str(entry.get("path") or "")
                low = entry_path.lower()
                if not (low == low_target or low.startswith(low_target + os.sep)):
                    continue
                lifecycle = str(entry.get("lifecycle") or "").upper()
                has_exact = has_exact or low == low_target
                if lifecycle == "PROTECTED":
                    problem = "protected_record_inside_target"
                    break
                if lifecycle in ("DISPOSABLE", "MISSING"):
                    continue
                if not (allowed == "all_under_target" or (isinstance(allowed, list) and str(entry.get("id")) in allowed)):
                    problem = "unreviewed_nondisposable_records"
                    break
                local[str(entry["id"])] = {
                    "artifact_id": entry["id"], "path": entry_path, "kind": entry.get("kind"),
                    "created_by": entry.get("created_by") or "cleanup_work_artifacts.py", "owner": entry.get("owner") or "cleanup",
                    "purpose": (entry.get("purpose") or "stale artifact") + " | reclassified DISPOSABLE by dispose_stale_batch: " + str(review.get("ownership_proof"))[:200],
                    "lifecycle": "DISPOSABLE", "scope_id": scope_id, "run_id": scope_id, "scope_root": scope_root_for(Path(entry_path)),
                    "size_bytes": int(entry.get("bytes") or 0),
                }
            if problem:
                refused.append({"path": str(target), "reason": problem})
                continue
            if not has_exact:
                local[f"batch:{scope_id}:{target}"] = {
                    "artifact_id": f"batch:{scope_id}:{target}", "path": str(target), "kind": "stale_artifact", "created_by": "cleanup_work_artifacts.py",
                    "owner": scope_id, "purpose": "stale artifact disposed by dispose_stale_batch: " + reason, "lifecycle": "DISPOSABLE",
                    "scope_id": scope_id, "run_id": scope_id, "scope_root": scope_root_for(target), "size_bytes": 0,
                }
            upserts.update(local)
            accepted.append(target)
        eligible = accepted
        if eligible and upserts:
            from work_paths import RegistryChanged, register_artifacts

            try:
                register_artifacts(list(upserts.values()), expected_manifest_sha256=digest)     # the only registry write of the classification
            except RegistryChanged:
                result["reasons"].append("registry_changed_during_plan")
                eligible = []
        if eligible:
            previous = {k: os.environ.get(k) for k in ("VNTEXT_ARTIFACT_SCOPE_ID", "VNTEXT_ARTIFACT_RUN_ID", "VNTEXT_ARTIFACT_SCOPE_ROOT")}
            os.environ.update({"VNTEXT_ARTIFACT_SCOPE_ID": scope_id, "VNTEXT_ARTIFACT_RUN_ID": scope_id, "VNTEXT_ARTIFACT_SCOPE_ROOT": str(ROOT)})
            try:
                report = cleanup_after_test(eligible, reason=reason, outcome="PASS")
            finally:
                for key, value in previous.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value
            result["cleanup_status"] = report.get("cleanup_status")
            result["disposed"] = [str(p) for p in eligible if not p.exists()]
            result["left"] = [str(p) for p in eligible if p.exists()]
            result["reclassified_records"] = len(upserts)
    after = protected_snapshot()
    result["protected_files"] = len(before)
    result["protected_unchanged"] = before == after
    if not result["protected_unchanged"]:
        result["reasons"].append("protected_data_changed")
    result["ok"] = bool(result["protected_unchanged"]) and not result["reasons"] and not result.get("left")
    return result


def _sha256_uncached(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def _transaction(function):
    """Run ``function`` as an integrity transaction: the memo is on only while a wrapper is active and the outermost one starts and ends it empty."""

    import functools

    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        global _TXN_DEPTH
        if _TXN_DEPTH == 0:
            _clear_integrity_cache()
        _TXN_DEPTH += 1
        try:
            return function(*args, **kwargs)
        finally:
            _TXN_DEPTH -= 1
            if _TXN_DEPTH == 0:
                _clear_integrity_cache()

    return wrapper


def _commit_fact_memo(function):
    """Facts about a full 40-hex commit id (its VERSION.txt, ancestry) are immutable, so one transaction asks git once per distinct commit."""

    import functools
    import re

    full = re.compile(r"[0-9a-fA-F]{40}")

    @functools.wraps(function)
    def wrapper(*args):
        if _TXN_DEPTH <= 0 or not all(isinstance(a, str) and full.fullmatch(a) for a in args):
            return function(*args)
        key = ("git", function.__name__) + tuple(a.lower() for a in args)
        if key in _INTEGRITY_CACHE:
            INTEGRITY_STATS["hits"] += 1
            return _INTEGRITY_CACHE[key]
        result = function(*args)
        _INTEGRITY_CACHE[key] = result
        return result

    return wrapper


_git_version_at = _commit_fact_memo(_git_version_at)
_git_is_ancestor = _commit_fact_memo(_git_is_ancestor)

# One quota snapshot is one integrity transaction: direct callers (the DEV workspace copy check) would otherwise re-verify the whole epoch chain uncached.
_project_size_snapshot = _transaction(_project_size_snapshot)
finalize_scope = _transaction(finalize_scope)
cleanup_after_test = _transaction(cleanup_after_test)
dispose_stale_batch = _transaction(dispose_stale_batch)
activate_prospective_epoch = _transaction(activate_prospective_epoch)
verify_prospective_epoch = _transaction(verify_prospective_epoch)


if __name__ == "__main__":
    raise SystemExit(main())
