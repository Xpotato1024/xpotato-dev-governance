"""Read-only, target-scoped structural reconciliation; not an authority service."""
from datetime import datetime, timezone
import hashlib
import json


def require(ok, message):
    if not ok:
        raise ValueError(message)


def instant(value):
    require(isinstance(value, str), "timestamp must be a string")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(result.tzinfo is not None, "timestamp requires timezone")
    return result.astimezone(timezone.utc)


def nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def unique_map(rows, kind):
    require(isinstance(rows, list), f"{kind} must be an array")
    result = {}
    for row in rows:
        require(isinstance(row, dict), f"{kind} row must be an object")
        key = row["id"]
        require(nonblank(key) and key not in result, f"duplicate or invalid {kind} ID")
        result[key] = row
    return result


def validate_manifest(manifest, records, roles):
    require(type(manifest["schema_version"]) is int and manifest["schema_version"] == 1, "continuity schema")
    obligations = unique_map(manifest["obligations"], "obligation")
    audits = unique_map(manifest["audits"], "audit")
    require(obligations and audits and manifest["targets"], "empty completion scope")
    criteria = set()
    for key, row in obligations.items():
        require(row["owner"] in roles, f"{key}: unknown owner")
        require(row["layer"] in {"L0","L1","L2","L3A","L3B","L4","L5"}, f"{key}: unknown layer")
        require(type(row["priority"]) is int and 0 <= row["priority"] <= 100, f"{key}: invalid priority")
        require(row["record_ids"] and all(r in records and records[r]["status"]=="active" for r in row["record_ids"]), f"{key}: unresolved record")
        require(nonblank(row["title"]), f"{key}: missing title")
        require(isinstance(row["depends_on"],list) and len(row["depends_on"])==len(set(row["depends_on"])) and set(row["depends_on"]) <= set(obligations), f"{key}: unresolved dependencies")
        checks = unique_map(row["criteria"], "criterion")
        require(checks and not (set(checks) & criteria), f"{key}: duplicate or missing criteria")
        criteria.update(checks)
        for criterion in checks.values():
            require(nonblank(criterion["statement"]) and criterion["verification"] in {"mechanical","independent_semantic","independent_hybrid"}, "invalid criterion")
    for key in obligations:
        pending, seen = list(obligations[key]["depends_on"]), set()
        while pending:
            dep = pending.pop()
            require(dep != key, f"obligation cycle: {key}")
            if dep not in seen:
                seen.add(dep)
                pending.extend(obligations[dep]["depends_on"])
    for audit in audits.values():
        require(nonblank(audit["scope"]), "empty audit scope")
    for key, target in manifest["targets"].items():
        required, optional, expected_audits = target["required_ids"], target["optional_ids"], target["audit_ids"]
        require(all(isinstance(x,list) and len(x)==len(set(x)) for x in (required,optional,expected_audits)), f"{key}: invalid target lists")
        require(required and not set(required) & set(optional) and set(required+optional)<=set(obligations), f"{key}: invalid target scope")
        require(expected_audits and set(expected_audits)<=set(audits), f"{key}: missing audit scope")
        for item in required+optional:
            deps = set(obligations[item]["depends_on"])
            require(deps <= (set(required) if item in required else set(required+optional)), f"{key}: out-of-scope dependency: {item}")
    return obligations, audits


def observation_digest(state):
    """A proposal binding, not evidence authentication or an execution claim."""
    payload = json.dumps(state, sort_keys=True, ensure_ascii=False,
                         separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def reconcile(registry, target_id, revision, now, state=None, include_all_candidates=False):
    """Claims are evaluated for structural completeness, not trusted as proof."""
    manifest = registry.continuity
    require(target_id in manifest["targets"], "unknown target")
    require(nonblank(revision), "candidate revision required")
    now = instant(now)
    target = manifest["targets"][target_id]
    obligations = {o["id"]:o for o in manifest["obligations"]}
    required, optional = set(target["required_ids"]), set(target["optional_ids"])
    scope = required | optional
    if state is None:
        state = {"schema_version":1,"target_id":target_id,"revision":revision,"snapshot":registry.snapshot,
                 "implementers":[],"items":{},"audits":{},"findings":[]}
    require(isinstance(state, dict), "observation state must be an object")
    require(type(state["schema_version"]) is int and state["schema_version"]==1 and state["target_id"]==target_id and
            state["revision"]==revision and state["snapshot"]==registry.snapshot, "stale or mismatched observation state")
    implementers=state["implementers"]
    require(isinstance(implementers,list) and all(nonblank(v) for v in implementers), "invalid implementers")
    items, audit_state = state["items"], state["audits"]
    require(isinstance(items,dict) and set(items)<=scope, "unexpected obligation observation")
    require(isinstance(audit_state,dict) and set(audit_state)<=set(target["audit_ids"]), "unexpected audit observation")

    def independent(receipt):
        return (isinstance(receipt, dict) and bool(implementers) and nonblank(receipt.get("reviewer")) and
                receipt["reviewer"] not in implementers and nonblank(receipt.get("evidence_ref")))

    claimed = set()
    for key, obs in items.items():
        require(isinstance(obs, dict), f"{key}: observation must be an object")
        status = obs["state"]
        require(status in {"open","queued","running","blocked","deferred","accepted","rejected"}, f"{key}: invalid state")
        if status=="accepted":
            receipts=unique_map(obs.get("receipts",[]),"receipt")
            criteria={c["id"] for c in obligations[key]["criteria"]}
            if set(receipts)==criteria and all(r.get("status")=="pass" and independent(r) for r in receipts.values()):
                claimed.add(key)
    accepted=set()
    pending=set(claimed)
    while pending:
        ready={k for k in pending if set(obligations[k]["depends_on"])<=accepted}
        if not ready:
            break
        accepted.update(ready)
        pending.difference_update(ready)

    blockers, review, candidates, optional_pending = [], [], [], []

    def schedule(kind, key, action, at):
        when = instant(at)
        if when > now:
            review.append({"kind":kind,"id":key,"action":action,"at":when.isoformat()})

    for key in sorted(scope):
        row, obs = obligations[key], items.get(key,{"state":"open"})
        status=obs["state"]
        if key in accepted:
            continue
        action="implement_or_investigate"
        due=True
        if status in {"running","queued"}:
            expired=instant(obs["lease_until"])<=now
            action="recover_stale_lease" if expired else "await_active_lease"
            due=expired
            if not expired:
                schedule("obligation",key,action,obs["lease_until"])
        elif status=="blocked":
            due=instant(obs["next_review_at"])<=now
            action="reconsider_blocker" if due else "await_blocker_review"
        elif status=="deferred":
            valid=(independent(obs) and nonblank(obs.get("waiver_ref")) and instant(obs["next_review_at"])>now)
            if valid and key in optional:
                schedule("obligation",key,"review_authorized_deferral_claim",obs["next_review_at"])
                continue
            action="required_item_cannot_be_deferred" if key in required else "reconsider_deferral"
            due=True
        elif status=="rejected":
            if key in optional and independent(obs) and nonblank(obs.get("decision_ref")):
                continue
            action="review_rejection"
        elif status=="accepted":
            action="repair_missing_or_untrusted_acceptance_claim"
        deps=sorted(set(row["depends_on"])-accepted)
        detail={"kind":"obligation","id":key,"state":status,"action":action,"owner":row["owner"],"layer":row["layer"],
                "missing_dependencies":deps,"required":key in required}
        if key in required:
            blockers.append(detail)
        else:
            optional_pending.append(detail)
        if due and not deps:
            candidates.append({**detail,"priority":row["priority"]})
        elif "next_review_at" in obs and not due:
            schedule("obligation",key,action,obs["next_review_at"])
    missing_audits=[]
    for key in sorted(target["audit_ids"]):
        obs=audit_state.get(key,{})
        require(isinstance(obs, dict), f"{key}: audit observation must be an object")
        if not (obs.get("status")=="pass" and independent(obs) and nonblank(obs.get("coverage_ref"))
                and obs.get("unassessed_scope")==[]):
            missing_audits.append(key)
            # A final product audit is actionable after required implementation
            # claims are ready. Keep it visible while those dependencies remain.
            if required <= accepted:
                candidates.append({"kind":"audit","id":key,"action":"perform_audit",
                                   "owner":"independent_reviewer","layer":"L4",
                                   "required":True,"priority":80,"missing_dependencies":[]})
    unresolved=[]
    findings=unique_map(state["findings"],"finding")
    for key, item in sorted(findings.items()):
        severity=item["severity"]
        disposition=item["disposition"]
        require(severity in {"blocking","unknown","nonblocking"}, f"{key}: invalid severity")
        require(disposition in {"open","resolved","deferred","rejected"}, f"{key}: invalid disposition")
        require(nonblank(item["description"]) and nonblank(item["owner"]), f"{key}: incomplete finding")
        if disposition=="resolved" and independent(item):
            continue
        if severity=="nonblocking" and independent(item):
            if disposition=="rejected" and nonblank(item.get("decision_ref")):
                continue
            if disposition=="deferred" and nonblank(item.get("waiver_ref")) and instant(item["next_review_at"])>now:
                schedule("finding",key,"reconsider_finding_deferral",item["next_review_at"])
                continue
        detail={"kind":"finding","id":key,"severity":severity,
                "action":"register_or_reconcile_finding","owner":item["owner"]}
        unresolved.append(detail)
        candidates.append({**detail,"required":True,"layer":"L4",
                           "priority":{"unknown":100,"blocking":95,"nonblocking":70}[severity],
                           "missing_dependencies":[]})
    # Optional open items still need an explicit disposition; never silently lose them.
    pending_work=bool(blockers or optional_pending or missing_audits or unresolved)
    candidates.sort(key=lambda x:(not x["required"],-x["priority"],x["kind"],x["id"]))
    limit=registry.project["budgets"]["max_reconcile_candidates"]
    require(type(limit) is int and limit > 0, "max_reconcile_candidates must be positive")
    digest=observation_digest(state)
    for candidate in candidates:
        candidate["blocking"]=True
        candidate["action_id"]=observation_digest({"target":target_id,"revision":revision,
            "snapshot":registry.snapshot,"observation":digest,"kind":candidate["kind"],
            "id":candidate["id"],"action":candidate["action"]})
    review.sort(key=lambda x:(x["at"],x["kind"],x["id"],x["action"]))
    status="structurally_ready_for_trusted_review"
    if pending_work:
        status="action_required" if candidates else "waiting"
        require(candidates or review, "unresolved target has neither a next action nor a wakeup")
    result = {"schema_version":1,"target_id":target_id,"revision":revision,"snapshot":registry.snapshot,
            "observation_digest":digest,
            "as_of":now.isoformat(),"required_total":len(required),"required_claims_structurally_complete":len(required & accepted),
            "required_blockers":blockers,"optional_pending_disposition":optional_pending,
            "missing_audits":missing_audits,"unresolved_findings":unresolved,
            "review_schedule":review,"candidate_actions":candidates[:limit],"remaining_candidate_count":max(0,len(candidates)-limit),
            "next_wakeup_at":review[0]["at"] if review else None,"status":status,
            "program_completion_authorized":False,"dispatch_authorized":False,"evidence_authenticated":False,
            "note":"Caller-supplied claims are not authenticated; no release, completion or execution authority is granted."}
    if include_all_candidates:
        result["all_candidate_actions"] = candidates
    return result
