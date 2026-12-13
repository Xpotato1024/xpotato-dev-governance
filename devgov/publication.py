"""One-shot publication from a trusted host, using immutable local Git objects.

The host owns the approved policy digest, actor and implementer ledger, expected
PR/CI binding, independent acquisition of live observations and the conditional
merge transaction. Run an independently installed copy of XDG with a trusted
Git object store and configuration. No candidate program, filters or hooks are
needed. The host must retain and check the referenced artifacts, authenticate
the live service and serialize writes against both expected refs. This adapter
does not install repository rules or make an external service transactional.
"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import re
import subprocess
from threading import Lock

from .cli import outside_candidate
from .continuity import instant, nonblank
from .core import canonical, read_json, require
from .policy import EvidenceAuthority, HEX256, PolicyEngine, digest


_SHA = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?\Z")
_BINDING = {"repository", "pull_number", "base_ref", "base_sha", "head_sha", "tested_sha", "state", "ci"}
_CI = {"run_id", "run_attempt", "workflow_id", "event", "status", "conclusion",
       "head_sha", "tested_sha", "source_sha256"}


def _git(root, *args, data=None):
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")
    try:
        return subprocess.check_output(
            ["git", "--no-replace-objects", "-C", str(root), *args],
            env=env, input=data, stderr=subprocess.PIPE, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("publication requires the local base, head and tested merge objects") from exc


def _tree(root, revision):
    entries = {}
    for row in _git(root, "ls-tree", "-r", "-z", "-l", revision).split(b"\0"):
        if row:
            header, path = row.split(b"\t", 1)
            mode, kind, oid, size = header.split()
            require(path not in entries and kind == b"blob" and mode in (b"100644", b"100755", b"120000"),
                    "unsupported or duplicate Git tree entry")
            entries[path] = (mode, oid, int(size))
    return entries


def _source_digest(root, entries):
    """Mirror verification.source_snapshot's clean tree encoding, without checkout."""
    result = hashlib.sha256()
    paths = sorted(entries, reverse=True)
    while paths:
        # Bound each batch by total blob size, except for a single larger blob.
        batch, size = [], 0
        while paths and (not batch or size + entries[paths[-1]][2] <= 8 * 1024 * 1024):
            path = paths.pop()
            batch.append(path)
            size += entries[path][2]
        ids = b"".join(entries[path][1] + b"\n" for path in batch)
        data = _git(root, "cat-file", "--batch", data=ids)
        cursor = 0
        for path in batch:
            mode, oid, length = entries[path]
            header = oid + b" blob " + str(length).encode() + b"\n"
            require(data.startswith(header, cursor), "unexpected Git blob header")
            cursor += len(header)
            blob = memoryview(data)[cursor:cursor + length]
            cursor += length
            require(data[cursor:cursor + 1] == b"\n", "truncated Git blob")
            cursor += 1
            entry = (["symlink", path.hex(), blob.hex()] if mode == b"120000" else
                     ["file", path.hex(), mode == b"100755", hashlib.sha256(blob).hexdigest()])
            result.update(canonical(entry) + b"\n")
        require(cursor == len(data), "unexpected trailing Git data")
    return result.hexdigest()


def committed_source_digest(repo, revision):
    """Derive the same fingerprint from a complete committed Git object."""
    root = Path(repo).resolve()
    require(isinstance(revision, str) and _SHA.fullmatch(revision), "full commit ID required")
    return _source_digest(root, _tree(root, revision))


def merge_candidate(repo, *, base_sha, head_sha, tested_sha):
    """Derive the changed paths and source digest of a two-parent test merge.

    Comparing complete trees includes both sides of renames, path deletions
    and mode changes. No state from the current index or worktree is trusted.
    """
    root = Path(repo).resolve()
    revisions = (base_sha, head_sha, tested_sha)
    require(all(isinstance(x, str) and _SHA.fullmatch(x) for x in revisions)
            and len(set(revisions)) == 3 and len(set(map(len, revisions))) == 1,
            "distinct full base, head and tested merge object IDs required")
    require(Path(os.fsdecode(_git(root, "rev-parse", "--show-toplevel").rstrip(b"\n"))).resolve() == root,
            "publication requires the Git worktree root")
    commit = _git(root, "cat-file", "commit", tested_sha)
    headers = commit.split(b"\n\n", 1)[0].splitlines()
    parents = [line[7:].decode("ascii") for line in headers if line.startswith(b"parent ")]
    require(parents == [base_sha, head_sha], "tested merge parents do not match the expected base and head")
    base, tested = _tree(root, base_sha), _tree(root, tested_sha)
    changed = sorted(path.decode("utf-8") for path in base.keys() | tested.keys()
                     if base.get(path) != tested.get(path))
    require(changed, "publication requires a nonempty change")
    return {"base_sha": base_sha, "head_sha": head_sha, "tested_sha": tested_sha,
            "paths": changed, "source_sha256": _source_digest(root, tested)}


def _validate_expected(expected):
    require(isinstance(expected, dict) and set(expected) == _BINDING and expected["state"] == "open"
            and nonblank(expected["repository"]) and nonblank(expected["base_ref"])
            and type(expected["pull_number"]) is int and expected["pull_number"] > 0,
            "an open, repository-bound pull request is required")
    ci = expected["ci"]
    require(isinstance(ci, dict) and set(ci) == _CI and ci["event"] == "pull_request"
            and ci["status"] == "completed" and ci["conclusion"] == "success"
            and all(type(ci[k]) is int and ci[k] > 0 for k in ("run_id", "run_attempt", "workflow_id"))
            and ci["head_sha"] == expected["head_sha"] and ci["tested_sha"] == expected["tested_sha"],
            "successful CI for the expected pull request and tested merge is required")


class PublicationController:
    """Consume one conditional merge callback at most once, even on transport error.

    Use a fresh controller for each explicitly reconciled publication. The host
    owns persistence across restarts and must reconcile an unknown outcome before
    submitting any other attempt. No callback return value certifies delivery.
    """

    def __init__(self, repo, *, policy_path, policy_sha256, trust_dir, ci_gate="github-pr-ci"):
        self.repo = Path(repo).resolve()
        self.policy_path = outside_candidate(policy_path, self.repo, "publication policy")
        self.trust_dir = outside_candidate(trust_dir, self.repo, "publication trust")
        require(isinstance(policy_sha256, str) and HEX256.fullmatch(policy_sha256) and nonblank(ci_gate),
                "approved policy digest and CI gate ID required")
        self.policy_sha256 = policy_sha256
        self.ci_gate = ci_gate
        self._lock = Lock()
        self._used = False

    def _authorize(self, request, expected, active_debt):
        policy = read_json(outside_candidate(self.policy_path, self.repo, "publication policy"))
        require(digest(policy) == self.policy_sha256, "publication policy changed")
        authority = EvidenceAuthority(self.trust_dir, candidate_root=self.repo)
        engine = PolicyEngine(policy, authority)
        stage = request["stage"]
        require(policy.get("l0") and policy.get("norm_catalog") and policy["required_norms"].get(stage)
                and self.ci_gate in policy["required_gates"].get(stage, []),
                "publication requires L0, a mandatory catalog and a mandatory CI gate")
        require(any(policy["norms"][key]["criteria"] for key in policy["required_norms"][stage]),
                "publication requires independent norm acceptance")
        decision = engine.evaluate(request, approvals=request.get("approvals", ()), active_debt=active_debt)
        require(decision["allowed"], "publication denied: " + ", ".join(decision["reasons"]))
        assessment = decision["norm_assessment"]
        coverage = assessment["inventory"]["coverage"]
        require(decision["l0_assessment"]["status"] == assessment["status"] == "pass"
                and coverage["configuration"] == "catalog" and coverage["stages"][stage]["status"] == "pass",
                "publication requires L0, catalog coverage and norm acceptance to pass")
        # The engine has authenticated these receipts, including the exact
        # source, revision, stage, actor role, expiry and uniqueness of gate IDs.
        receipt = next(r["payload"] for r in request["gate_receipts"] if r["payload"]["id"] == self.ci_gate)
        require(nonblank(receipt.get("evidence_ref")) and receipt.get("evidence_sha256")
                and canonical(receipt["observation"].get("publication")) == canonical(expected),
                "signed CI receipt must bind the exact publication observation and evidence")
        require(decision["valid_until"] and instant(decision["valid_until"]) > datetime.now(timezone.utc),
                "publication authorization has expired")
        return decision

    def run(self, request, *, expected, observe, merge, active_debt=()):
        """Validate the host's complete merge request and submit once or raise.

        The host supplies its expected PR/CI binding and an authenticated
        observe() returning that same shape freshly on each call. The signed
        CI verification receipt must contain observation.publication = expected.
        The merge callback is bound by the host to this repository, PR and base
        ref. It must check both expected SHAs before committing the side effect.
        """
        require(callable(observe) and callable(merge), "live observer and conditional merge callback required")
        request, expected, active_debt = deepcopy((request, expected, active_debt))
        _validate_expected(expected)
        require(isinstance(request, dict) and request.get("action") == "merge"
                and request.get("stage") in ("pr", "merge") and request.get("revision") == expected["head_sha"]
                and request.get("implementers"), "a head-bound merge with a complete implementer ledger is required")
        candidate = merge_candidate(self.repo, **{k: expected[k] for k in ("base_sha", "head_sha", "tested_sha")})
        require(request.get("source_sha256") == expected["ci"]["source_sha256"] == candidate["source_sha256"],
                "publication source digest mismatch")
        paths = request.get("paths")
        require(isinstance(paths, list) and all(nonblank(p) for p in paths) and sorted(paths) == candidate["paths"],
                "publication requires the complete changed path set")
        # A host may spend time querying the service. Reload the policy and
        # recheck every signature and active grant after the final observation.
        for _ in range(2):
            require(canonical(observe()) == canonical(expected), "pull request or CI observation changed")
            decision = self._authorize(request, expected, active_debt)
        with self._lock:
            require(not self._used, "publication callback already consumed")
            self._used = True
        result = merge(expected_base_sha=expected["base_sha"], expected_head_sha=expected["head_sha"],
                       tested_sha=expected["tested_sha"])
        return {"decision": decision, "result": result, "program_completion_authorized": False}
