"""Small deterministic registry and recovery planning prototype."""
import argparse
import fnmatch
import hashlib
import json
from pathlib import Path, PurePosixPath
import sys


def require(ok, message):
    if not ok:
        raise ValueError(message)


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def read_json(path):
    def unique(items):
        out = {}
        for k, v in items:
            require(k not in out, f"duplicate JSON key {k}: {path}")
            out[k] = v
        return out
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique,
                      parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))


def unique_ids(items):
    ids = [r["id"] for r in items]
    require(len(ids) == len(set(ids)), "duplicate IDs")
    return set(ids)


def active(r):
    return r["status"] == "active"


def walk(graph, roots):
    pending, found = list(roots), set()
    while pending:
        key = pending.pop()
        require(key in graph, f"unknown or inactive ID: {key}")
        if key not in found:
            found.add(key)
            pending.extend(graph[key])
    return sorted(found)


def acyclic(graph):
    for key, deps in graph.items():
        require(key not in walk(graph, deps), f"cycle at {key}")


class Registry:
    def __init__(self, root):
        self.root = Path(root)
        self.framework = read_json(self.root / "governance/framework.json")
        self.project = read_json(self.root / "governance/project.json")
        self.continuity = read_json(self.root / "governance/continuity.json")
        target_path = self.root / "governance/development-target.json"
        self.development_target = read_json(target_path) if target_path.exists() else None
        self.contracts = {}
        for path in sorted((self.root / "governance/contracts").glob("*.json")):
            require(not path.is_symlink() and path.resolve().is_relative_to(self.root.resolve()),
                    f"contract must be a repository file: {path.name}")
            self.contracts[path.stem] = read_json(path)
        rows = []
        for path in sorted((self.root / "governance/records").glob("*.json")):
            row = read_json(path)
            require(path.stem == row["id"], f"filename mismatch: {path}")
            rows.append(row)
        unique_ids(rows)
        self.records = {r["id"]: r for r in rows}
        self.validate()
        self.snapshot = digest([self.framework, self.project, self.records, self.continuity,
                                self.development_target, self.contracts])

    def validate(self):
        f, p, records = self.framework, self.project, self.records
        require(f["schema_version"] == p["schema_version"] == 1, "unsupported schema")
        require(unique_ids(f["principles"]) == {f"P{i:02}" for i in range(1,15)}, "principle IDs")
        require(unique_ids(f["layers"]) == {f"L{i}" for i in range(6)}, "layer IDs")
        roles = unique_ids(f["roles"])
        from .continuity import nonblank, validate_manifest
        validate_manifest(self.continuity, records, roles)
        if self.development_target is not None:
            target = self.development_target
            require(type(target.get("schema_version")) is int and target["schema_version"] == 1,
                    "unsupported development target schema")
            unique_ids(target["requirements"])
            obligation_ids = {row["id"] for row in self.continuity["obligations"]}
            require(target["requirements"] and all(row["obligation"] in obligation_ids and row["acceptance"] and row["verification"]
                    for row in target["requirements"]), "incomplete development acceptance inventory")
        if self.contracts:
            from .contracts import validate_contract
            for key, contract in self.contracts.items():
                require(key == contract["id"], "contract filename mismatch")
                validate_contract(contract)
        profiles = f["model_profiles"]
        classes = unique_ids(profiles["classes"])
        require(classes == {"D0","T0","T1","T2","T3"}, "invalid workload classes")
        require(all(c["kind"] == ("machine" if c["id"]=="D0" else "model")
                    for c in profiles["classes"]), "invalid workload kind")
        role_classes = profiles["role_class_candidates"]
        require(set(role_classes) <= roles, "unknown model role")
        for role, allowed in role_classes.items():
            require(bool(allowed) and set(allowed)<=classes, f"invalid classes for {role}")
            if role in {"runner","policy_engine","machine_reconciler"}:
                require(allowed==["D0"], f"machine role must bypass model: {role}")
            else:
                require("D0" not in allowed, f"invalid model role: {role}")
        catalog = f["model_catalog"]
        unique_ids(catalog["models"])
        for model in catalog["models"]:
            require(model["default_class"] in classes-{"D0"}, "invalid candidate class")
            require(model["source"] in catalog["sources"], "unknown catalog source")
            require(model["qualification"]=="unmeasured", "catalog does not establish qualification")
            require(bool(model["roles"]) and all(role in role_classes and
                    model["default_class"] in role_classes[role] for role in model["roles"]),
                    f"invalid candidate role: {model['id']}")
        routes = f["routing"]["rules"]
        causes = [r["cause"] for r in routes]
        require(set(causes) == {"L0","L1","L2","L3A","L3B","L4","L5"} and len(causes)==7, "route coverage")
        require(all(r["owner"] in roles for r in routes), "unknown route owner")
        require(all(not r["auto_eligible"] or r["cause"] in {"L3A","L3B"} for r in routes), "unsafe auto route")
        require(set(f["routing"]["known_signals"].values()) <= set(causes), "unknown signal target")
        require({x["id"] for x in f["objectives"]} == {"quality","continuity","governance","velocity"}, "objectives")
        require(bool(records), "empty registry")
        successors = {}
        for key, r in records.items():
            require("bootstrap" not in r or type(r["bootstrap"]) is bool,
                    f"bootstrap export must be an explicit boolean: {key}")
            require(r["status"] in {"active","superseded","retired"}, f"invalid status: {key}")
            require(r["kind"] in {"decision","policy","contract","requirement"}, f"invalid kind: {key}")
            scope = r["scope"]
            require(scope == ["*"] or (scope and set(scope) <= set(p["components"])), f"invalid scope: {key}")
            deps = r["depends_on"]
            require(set(deps) <= set(records), f"unknown dependency: {key}")
            require(not active(r) or all(active(records[d]) for d in deps), f"stale dependency: {key}")
            prior = r.get("supersedes", [])
            if isinstance(prior, str):
                prior = [prior]
            require(isinstance(prior, list) and ("supersedes" not in r or prior), f"invalid predecessor: {key}")
            if len(prior) > 1 or r["status"] == "retired":
                require(nonblank(r.get("rationale")), f"missing rationale: {key}")
            for predecessor in prior:
                require(isinstance(predecessor, str) and predecessor in records and predecessor not in successors,
                        f"invalid predecessor: {key}")
                old = records[predecessor]
                require(old["status"] == "superseded" and old["kind"] == r["kind"], f"invalid supersession: {key}")
                successors[predecessor] = key
            ref = r["data"].get("ref")
            if ref:
                self.resolve_ref(ref)
            if "contract_file" in r["data"]:
                self.resolve_contract(r["data"]["contract_file"])
        require(set(successors) == {k for k,r in records.items() if r["status"] == "superseded"}, "incomplete supersession")
        acyclic({k:r["depends_on"] for k,r in records.items()})
        acyclic({k:[successors[k]] if k in successors else [] for k in records})
        for k, v in p["budgets"].items():
            require(type(v) is int and v>0, f"invalid budget: {k}")
        scheduled = set()
        for stage,s in p["stages"].items():
            require(type(s["budget_s"]) is int and s["budget_s"]>0, f"invalid budget: {stage}")
            require(s["checks"] and len(s["checks"])==len(set(s["checks"])), f"invalid checks: {stage}")
            require(set(s["checks"]) <= set(p["checks"]), f"unknown check: {stage}")
            require(sum(p["checks"][c]["timeout_s"] for c in s["checks"]) <= s["budget_s"], f"stage budget exceeded: {stage}")
            scheduled.update(s["checks"])
        require(scheduled == set(p["checks"]), "unscheduled checks")
        live = set(self.graph())
        for k,c in p["checks"].items():
            require(type(c["timeout_s"]) is int and c["timeout_s"]>0, f"invalid timeout: {k}")
            require(c["layer"] in f["test_strategy"]["layers"], f"invalid layer: {k}")
            require(c["argv"] and all(isinstance(v,str) and v for v in c["argv"]), f"invalid argv: {k}")
            require(c["covers"] and set(c["covers"]) <= live, f"invalid coverage: {k}")

    def resolve_ref(self, ref):
        require(ref.startswith("framework#/"), f"unsupported ref: {ref}")
        target = self.framework
        for part in ref.removeprefix("framework#/").split("/"):
            require(isinstance(target, dict) and part in target, f"unresolved ref: {ref}")
            target = target[part]
        return target

    def record(self, key):
        row = self.records[key]
        ref = row["data"].get("ref")
        contract_file = row["data"].get("contract_file")
        contract = self.resolve_contract(contract_file) if contract_file is not None else None
        return {"snapshot": self.snapshot, "record": row,
                "resolved_refs": {ref: self.resolve_ref(ref)} if ref else {},
                "resolved_contracts": {contract["id"]: contract} if contract else {}}

    def resolve_contract(self, contract_file):
        require(isinstance(contract_file, str), "contract_file must be a canonical repository path")
        path = PurePosixPath(contract_file)
        require(path.parts == ("governance", "contracts", path.name)
                and contract_file == str(path) and path.suffix == ".json"
                and not any(x in contract_file for x in ["\\", ":", "*", "?", "["]),
                "contract_file must name governance/contracts/ID.json")
        require(path.stem in self.contracts, f"unresolved contract_file: {contract_file}")
        return self.contracts[path.stem]

    def graph(self):
        return {k:r["depends_on"] for k,r in self.records.items() if active(r)}

    def active_record(self, key):
        require(key in self.records and active(self.records[key]), "unknown active record")
        return {k:v for k,v in self.records[key].items() if k not in {"rationale", "supersedes"}}

    def affected_checks(self, records):
        selected = set(records)
        return {k:c for k,c in sorted(self.project["checks"].items()) if selected.intersection(c["covers"])}

    def context(self, paths, ids, limit=None):
        require(paths or ids, "select at least one path or ID")
        components = set()
        for path in paths:
            pp = PurePosixPath(path)
            require(path and path==str(pp) and not pp.is_absolute() and ".." not in pp.parts
                    and not any(x in path for x in ["\\",":","*","?","["]), f"invalid path: {path}")
            found = {k for k, pats in self.project["components"].items()
                     if any(fnmatch.fnmatchcase(path, p) for p in pats)}
            require(found, f"unmapped path: {path}")
            components.update(found)
        graph = self.graph()
        for key in ids:
            require(key in graph, f"unknown or inactive ID: {key}")
            components.update(x for x in self.records[key]["scope"] if x!="*")
        selected = walk(graph, set(ids) | {k for k,r in self.records.items() if active(r)
                         and (r["scope"]==["*"] or set(r["scope"]) & components)})
        resolved, contracts = [], {}
        for key in selected:
            row = self.active_record(key)
            resolved.append(row)
            if "contract_file" in row["data"]:
                contract = self.resolve_contract(row["data"]["contract_file"])
                contracts[contract["id"]] = contract
        checks = self.affected_checks(selected)
        packet = {"snapshot":self.snapshot,"components":sorted(components),
                  "records":resolved,
                  "resolved_refs":{ref:self.resolve_ref(ref) for ref in sorted({
                      self.records[key]["data"]["ref"] for key in selected
                      if "ref" in self.records[key]["data"]})},
                  "resolved_contracts":dict(sorted(contracts.items())),
                  "check_definitions":checks,
                  "checks":list(checks)}
        if limit is None:
            limit = self.project["budgets"]["default_context_bytes"]
        require(type(limit) is int and limit>0, "invalid context budget")
        require(len(canonical(packet))+1<=limit, "context overflow; partition or retrieve by ID; no truncation")
        return packet

    def impact(self, key):
        graph = self.graph()
        reverse = {k:[] for k in graph}
        for child,deps in graph.items():
            for dep in deps:
                reverse[dep].append(child)
        return walk(reverse,[key])

    def route(self, detected, signal, attempts):
        require(detected in {"L0","L1","L2","L3","L3A","L3B","L4","L5"}, "unknown detection layer")
        require(type(attempts) is int and attempts>=0, "invalid attempt count")
        routing = self.framework["routing"]
        cause = routing["known_signals"].get(signal)
        out = {"snapshot":self.snapshot,"detected":detected,"signal":signal,
               "cause_hypothesis":cause,"attempts":attempts,"permission_granted":False}
        if cause is None:
            return {**out,"action":routing["unknown_action"],"auto_eligible":False}
        route = next(r for r in routing["rules"] if r["cause"]==cause)
        if route["auto_eligible"] and attempts>=self.project["budgets"]["max_same_fingerprint_attempts"]:
            return {**out,"action":routing["exhausted_action"],"auto_eligible":False}
        return {**out,**route}

    def model_candidates(self, role, task_class):
        profiles = self.framework["model_profiles"]
        require(role in profiles["role_class_candidates"], "unknown candidate role")
        require(task_class in profiles["role_class_candidates"][role],
                "workload class not allowed for role")
        catalog = self.framework["model_catalog"]
        candidates = [m["id"] for m in catalog["models"]
                      if m["default_class"]==task_class and role in m["roles"]]
        return {"snapshot":self.snapshot, "role":role, "task_class":task_class,
                "execution_kind":"machine" if task_class=="D0" else "model",
                "candidate_ids":sorted(candidates), "qualified_ids":[],
                "permission_granted":False, "catalog_as_of":catalog["as_of"]}

    def plan(self, stage):
        require(stage in self.project["stages"], f"unknown stage: {stage}")
        value = self.project["stages"][stage]
        return {"snapshot":self.snapshot,"stage":stage,"budget_s":value["budget_s"],
                "checks":[{"id":k,**self.project["checks"][k]} for k in value["checks"]],
                "overall_approval":False,"executed":False}


def _write_result(value, pretty=False):
    """Presentation changes do not alter canonical evidence or MCP framing."""
    encoded = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False).encode("utf-8")
               if pretty else canonical(value))
    sys.stdout.buffer.write(encoded + b"\n")


def installed_version():
    from importlib.metadata import PackageNotFoundError, version
    try:
        return version("xpotato-dev-governance")
    except PackageNotFoundError:
        return None


class _Version(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        installed = installed_version()
        if installed is None:
            parser.error("XDG package metadata unavailable")
        print("xdg", installed)
        parser.exit()


def _build_parser():
    p=argparse.ArgumentParser(prog="xdg", description="Deterministic development checks, evidence and production control.")
    p.add_argument("--version", action=_Version, nargs=0, help="show the installed XDG version and exit")
    p.add_argument("--root",help="project root containing governance/ (default: current directory)")
    p.add_argument("--pretty",action="store_true",help="indent command JSON for reading; does not change evidence files or MCP")
    sub=p.add_subparsers(dest="cmd",required=True)
    sub.add_parser("validate",help="validate registry references, dependencies and project configuration")
    c=sub.add_parser("context",help="resolve current scoped rules and their dependencies")
    c.add_argument("--path",action="append",default=[],help="project-relative affected path; repeat for multiple paths")
    c.add_argument("--id",action="append",default=[],help="additional record ID; repeat for multiple records")
    c.add_argument("--max-bytes",type=int,help="maximum UTF-8 bytes; reject overflow instead of truncating rules")
    sub.add_parser("record",help="read one canonical record, including historical records").add_argument("id",help="record ID")
    sub.add_parser("impact",help="list affected records, checks and linked obligations").add_argument("id",help="changed record ID")
    r=sub.add_parser("route",help="route a diagnosed failure to its responsible layer")
    r.add_argument("--detected",required=True,help="layer where the failure was observed")
    r.add_argument("--signal",required=True,help="diagnostic signal declared by the framework")
    r.add_argument("--attempts",type=int,default=0,help="attempts already made for this failure (default: 0)")
    mc=sub.add_parser("model-candidates",help="list catalog candidates without granting execution authority")
    mc.add_argument("--role",required=True,help="framework role, such as worker or orchestrator")
    mc.add_argument("--class",dest="task_class",required=True,help="declared workload class")
    sub.add_parser("plan",help="show the declared checks and time budget without executing them").add_argument("--stage",required=True,help="project stage, such as local, pr or release")
    vf=sub.add_parser("verify",help="execute the declared local check plan and save evidence")
    vf.add_argument("--stage",required=True,help="project stage whose declared checks will run")
    mode=vf.add_mutually_exclusive_group()
    mode.add_argument("--output",default=".evidence/verification",
                      help="evidence directory, relative to --root unless absolute")
    mode.add_argument("--check-report",metavar="FILE",
                      help="check an existing result.json against a clean checkout; run no checks")
    vf.add_argument("--revision",help="full tested commit ID required with --check-report")
    vf.add_argument("--base",help="expected base commit of a two-parent PR test merge")
    vf.add_argument("--head",help="expected PR head commit of a two-parent PR test merge")
    rc=sub.add_parser("reconcile",help="report target obligations and next actions without authorizing completion")
    rc.add_argument("--target",required=True,help="target ID declared in the continuity contract")
    rc.add_argument("--revision",help="candidate revision (default: current Git HEAD)")
    rc.add_argument("--as-of",help="evaluation time as an ISO 8601 timestamp (default: current time)")
    rc.add_argument("--state",help="JSON observation state; claims here are not authenticated receipts")
    rc.add_argument("--check",action="store_true",
                    help="exit 1 unless structurally ready; does not grant completion")
    from .cli import register as register_extensions
    extended=register_extensions(sub)
    # Suppression preserves a global --pretty when no subcommand flag is given.
    for command in sub.choices.values():
        command.add_argument("--pretty",action="store_true",default=argparse.SUPPRESS,
                             help="indent command JSON for reading (unavailable for MCP stdio)")
    return p, extended


def main(argv=None):
    p, extended = _build_parser()
    a=p.parse_args(argv)
    try:
        if a.root is None:
            if a.cmd == "production":
                from .production_cli import standalone_report, dispatch
                if standalone_report(a):
                    value, code = dispatch(None, a)
                    _write_result(value, a.pretty)
                    return code
            a.root = "."
        if a.cmd=="init":
            from .project import initialize_project
            out=initialize_project(a.root,a.project_id,a.goal,a.criterion,json.loads(a.check_argv))
            _write_result(out,a.pretty)
            return 0
        if a.cmd=="mcp":
            require(not a.pretty,"--pretty is unavailable for MCP stdio")
            from .mcp import main as mcp_main
            options=["--root",a.root]
            if a.allow_execution:
                options.append("--allow-execution")
            for name in ("database","trust_dir","policy","production_database"):
                if getattr(a,name):
                    options.extend(["--"+name.replace("_","-"),getattr(a,name)])
            return mcp_main(options)
        reg=Registry(a.root)
        exit_code=0
        if a.cmd in extended:
            from .cli import dispatch
            out,exit_code=dispatch(reg,a)
        elif a.cmd=="validate":
            out={"status":"pass","snapshot":reg.snapshot,"records":len(reg.records)}
        elif a.cmd=="context":
            out=reg.context(a.path,a.id,a.max_bytes)
        elif a.cmd=="record":
            out=reg.record(a.id)
        elif a.cmd=="impact":
            affected = reg.impact(a.id)
            out = {"snapshot": reg.snapshot, "affected": affected, "checks": list(reg.affected_checks(affected)),
                   "obligations": sorted(o["id"] for o in reg.continuity["obligations"]
                                         if set(o["record_ids"]).intersection(affected))}
        elif a.cmd=="route":
            out=reg.route(a.detected,a.signal,a.attempts)
        elif a.cmd=="model-candidates":
            out=reg.model_candidates(a.role,a.task_class)
        elif a.cmd=="verify" and a.check_report is not None:
            from .handoff import check_report
            require(a.revision, "--check-report requires the expected --revision")
            out=check_report(reg,a.stage,a.check_report,a.revision,a.base,a.head)
        elif a.cmd=="verify":
            require(a.revision is None and a.base is None and a.head is None,
                    "--revision, --base and --head require --check-report")
            from .verification import run_verification
            output=Path(a.output)
            if not output.is_absolute():
                output=reg.root/output
            out=run_verification(reg,a.stage,output)
            exit_code=0 if out["status"]=="pass" else 1
        elif a.cmd=="reconcile":
            from .continuity import reconcile
            from datetime import datetime, timezone
            import subprocess
            revision=a.revision
            if not revision:
                head=subprocess.run(["git","rev-parse","HEAD"],cwd=reg.root,
                                    text=True,capture_output=True,check=False)
                require(head.returncode==0,"candidate revision unavailable; use --revision or a Git checkout")
                revision=head.stdout.strip()
            state=read_json(Path(a.state)) if a.state else None
            require(not a.state or isinstance(state,dict),"observation state must be an object")
            out=reconcile(reg,a.target,revision,a.as_of or datetime.now(timezone.utc).isoformat(),state)
            if a.check and out["status"]!="structurally_ready_for_trusted_review":
                exit_code=1
        else:
            out=reg.plan(a.stage)
        _write_result(out,a.pretty)
        return exit_code
    except (ValueError,KeyError,TypeError,OSError,RecursionError) as e:
        label = "l0_input_error: " if a.cmd == "policy-conflicts" else ""
        print(f"xdg: {label}{e}",file=sys.stderr)
        return 2
