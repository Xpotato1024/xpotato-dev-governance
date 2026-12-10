"""Bounded differential oracle for linked L0 permits and denials.

The oracle expands scopes into sets of (concrete path, integer tick) cells.
It never calls Rule.covers, contains, overlaps or the production link resolver.
The chosen tree has witnesses for every strict containment and disjointness
between the enumerated scopes, including descendants and sibling prefixes.
"""
from datetime import datetime, timedelta, timezone
from itertools import product
import unittest

from devgov.l0 import analyze_l0, assess_l0

ORIGIN = datetime(2026, 12, 10, tzinfo=timezone.utc)
PATHS = ("a", "a/b", "a/x", "a/x/y", "a/xy", "ab", "ab/x", "b", "example")
TICKS = (-1, 0, 1, 2, 3)
SCOPES = (("prefix", "."), ("prefix", "a"), ("prefix", "a/x"),
          ("path", "a"), ("path", "a/x"), ("path", "a/x/y"),
          ("prefix", "ab"), ("path", "b"))
INTERVALS = ((0, 2), (1, 3), (1, 2))
REQUEST = {"actor": "worker", "target_id": "product", "action": "implement",
           "stage": "local", "profile": "standard"}
POLICY = {"required_gates": {"local": []}, "profiles": {"standard": {}}}


def time(tick):
    return ORIGIN + timedelta(seconds=tick)


def row(name, effect, shape, interval):
    field, base = shape
    return {"id": name, "effect": effect, "actor": "worker", "target": "product",
            "action": "implement", "stage": "local", "profile": "standard",
            field: base, "from": time(interval[0]).isoformat().replace("+00:00", "Z"),
            "until": time(interval[1]).isoformat().replace("+00:00", "Z")}


def policy(rows):
    return {**POLICY, "l0": {"schema_version": 1, "authority": "owner", "rules": rows}}


def extension(r):
    field = "prefix" if "prefix" in r else "path"
    base = r[field]
    parts = [] if base == "." else base.split("/")
    selected = [p for p in PATHS if
                (p == base if field == "path" else p.split("/")[:len(parts)] == parts)]
    return {(p, t) for p, t in product(selected, TICKS)
            if r["from"] <= time(t).isoformat().replace("+00:00", "Z") < r["until"]}


def reference(rows, cells, path, tick):
    active = [r for r in rows if (path, tick) in cells[r["id"]]]
    permits = {r["id"] for r in active if r["effect"] == "permit"}
    blocked, excepted, conflicts = set(), set(), set()
    for d in (r for r in active if r["effect"] == "deny"):
        allowed_links = set(d.get("except_permits", []))
        unresolved = permits - allowed_links - set(d.get("restricts", []))
        conflicts.update((d["id"], p) for p in unresolved)
        if permits & allowed_links and not unresolved:
            excepted.add(d["id"])
        else:
            blocked.add(d["id"])
    return permits, blocked, excepted, conflicts


class LinkedReferenceTests(unittest.TestCase):
    def compare(self, rows, cells, *, reverse=False):
        cfg = policy(list(reversed(rows)) if reverse else rows)
        expected = {kind: set() for kind in ("conflicts", "restrictions", "exceptions")}
        for d, p in product((r for r in rows if r["effect"] == "deny"),
                            (r for r in rows if r["effect"] == "permit")):
            if cells[d["id"]] & cells[p["id"]]:
                kind = ("restrictions" if p["id"] in d.get("restricts", []) else
                        "exceptions" if p["id"] in d.get("except_permits", []) else "conflicts")
                expected[kind].add((d["id"], p["id"]))
        analysis = analyze_l0(cfg)
        self.assertEqual(analysis["status"], "blocked" if expected["conflicts"] else "pass")
        for kind, pairs in expected.items():
            self.assertEqual({(r["deny"], r["permit"]) for r in analysis[kind]}, pairs)
            for item in analysis[kind]:
                witness = item["witness"]
                shared = cells[item["deny"]] & cells[item["permit"]]
                first = min(t for _, t in shared)
                self.assertEqual(witness["at"], time(first).isoformat())
                self.assertEqual(witness["until"], time(1 + max(t for _, t in shared)).isoformat())
                self.assertIn((witness["path"], first), shared)
        # Compare each cell and a multi-path request, plus the empty request.
        for tick in TICKS:
            want = {p: reference(rows, cells, p, tick) for p in PATHS}
            for requested in [[p] for p in PATHS] + [list(PATHS), []]:
                result = assess_l0(cfg, None, REQUEST, requested, time(tick))
                allowed = bool(requested) and all(want[p][0] and not want[p][1] for p in requested)
                self.assertEqual(result["status"], "pass" if allowed else "blocked",
                                 (rows, requested, tick))
                self.assertEqual(result["escalation"],
                                 "L0" if any(want[p][3] for p in requested) else None)
                self.assertEqual([e["path"] for e in result["paths"]], sorted(requested))
                for entry in result["paths"]:
                    p = entry["path"]
                    actual = (set(entry["permits"]), set(entry["denials"]),
                              set(entry["excepted_denials"]),
                              {(c["deny"], c["permit"]) for c in entry["conflicts"]})
                    self.assertEqual(actual, want[p], (rows, p, tick))

    def test_overlapping_and_adjacent_pairs(self):
        # Keep the original 6 x 6 x 2 cases, including touching half-open intervals.
        scopes = [("prefix", "."), ("prefix", "a"), ("path", "a"),
                  ("path", "a/b"), ("prefix", "ab"), ("path", "b")]
        for left, right, delay in product(scopes, scopes, (0, 1)):
            p, d = row("p", "permit", left, (0, 1)), row("d", "deny", right, (delay, 2))
            self.compare([p, d], {"p": extension(p), "d": extension(d)})

    def test_all_link_kinds_on_small_tree_and_time_intervals(self):
        shapes = list(product(SCOPES, INTERVALS))
        for left, right in product(shapes, repeat=2):
            p, d = row("p", "permit", *left), row("d", "deny", *right)
            cells = {"p": extension(p), "d": extension(d)}
            for link in (None, "restricts", "except_permits", "both"):
                candidate = dict(d)
                if link in ("restricts", "both"):
                    candidate["restricts"] = ["p"]
                if link in ("except_permits", "both"):
                    candidate["except_permits"] = ["p"]
                valid = (link is None or
                         link == "restricts" and cells["d"] <= cells["p"] or
                         link == "except_permits" and cells["p"] < cells["d"])
                if valid:
                    self.compare([p, candidate], cells)
                else:
                    with self.assertRaises(ValueError):
                        analyze_l0(policy([p, candidate]))
                    with self.assertRaises(ValueError):
                        assess_l0(policy([p, candidate]), None, REQUEST, ["a"], time(1))

    def test_multiple_denials_and_permits_all_valid_link_subsets(self):
        rows = [row("p", "permit", ("prefix", "."), (0, 3)),
                row("q", "permit", ("path", "a/x"), (1, 2)),
                row("d", "deny", ("prefix", "a"), (0, 3)),
                row("e", "deny", ("prefix", "a/x"), (1, 3))]
        cells = {r["id"]: extension(r) for r in rows}
        # Enumerate all independent choices: restrict the broad permit and/or
        # except the narrow permit for each denial. Every omitted link is a
        # genuine conflict, even if a second permit has a valid exception.
        for dr, dx, er, ex in product((False, True), repeat=4):
            current = [*rows[:2], {**rows[2], "restricts": ["p"] if dr else [],
                       "except_permits": ["q"] if dx else []},
                       {**rows[3], "restricts": ["p"] if er else [],
                        "except_permits": ["q"] if ex else []}]
            self.compare(current, cells)
            self.compare(current, cells, reverse=True)
