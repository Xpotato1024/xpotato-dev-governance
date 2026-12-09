// Modified from Xpotato-Hub packages/hub-review-permit/permit.mjs.
// Compatibility-only transaction adapter for upstream regression tests.
// Not part of the XDG public API; storage/identity/permit ownership belongs to the host.
// Copyright (c) 2026 The Xpotato-Hub Authors; see licenses/hub.
import { targetFields, bindingFields, isId, hasTarget, hasBinding, sameFields,
  pick, deny, evidenceFailure } from '../review-evidence.mjs'

export const SHADOW_SCOPE = 'hub-review-permit:shadow'
export const PERMIT_TTL_MS = 60_000

function authorized(principal, target) {
  return hasTarget(target) && hasTarget(principal) && isId(principal.ownerId) &&
    principal.scope === SHADOW_SCOPE && sameFields(principal, target, targetFields)
}

function validClock(nowMs) {
  return Number.isSafeInteger(nowMs) && nowMs >= 0 && nowMs <= Number.MAX_SAFE_INTEGER - PERMIT_TTL_MS
}

async function transact(repository, target, decisionId, transition) {
  try {
    return await repository.transact({ target: pick(target, targetFields), decisionId }, transition)
  } catch {
    return deny('repository-unavailable').result
  }
}

export async function recordApproval(repository, principal, decision) {
  if (!authorized(principal, decision?.binding)) return deny('wrong-scope').result
  if (decision.kind !== 'human-approval' || !isId(decision.id) || !hasBinding(decision.binding)) {
    return deny('invalid-approval').result
  }

  const decisionId = decision.id
  const binding = pick(decision.binding, bindingFields)
  const ownerId = principal.ownerId
  return transact(repository, binding, decisionId, ({ nowMs, snapshot, permit }) => {
    if (permit != null) return deny('replay')
    if (!validClock(nowMs)) return deny('unknown-clock')
    const reason = evidenceFailure(snapshot, binding, ownerId)
    if (reason) return deny(reason)

    const expiresAtMs = nowMs + PERMIT_TTL_MS
    return {
      result: { kind: 'approval-recorded', decisionId, expiresAtMs },
      write: { ownerId, binding, issuedAtMs: nowMs, expiresAtMs, consumedAtMs: null },
    }
  })
}

export async function evaluateShadow(repository, principal, request) {
  if (!authorized(principal, request?.target)) return deny('wrong-scope').result
  if (!isId(request.decisionId)) return deny('invalid-request').result

  const decisionId = request.decisionId
  const target = pick(request.target, targetFields)
  const ownerId = principal.ownerId
  return transact(repository, target, decisionId, ({ nowMs, snapshot, permit }) => {
    if (permit == null) return deny('unknown-permit')
    if (!hasBinding(permit.binding) || permit.ownerId !== ownerId ||
        !sameFields(permit.binding, target, targetFields)) return deny('wrong-scope')
    if (permit.consumedAtMs !== null) return deny('replay')
    if (!validClock(nowMs) || !validClock(permit.issuedAtMs) || nowMs < permit.issuedAtMs ||
        permit.expiresAtMs !== permit.issuedAtMs + PERMIT_TTL_MS) return deny('unknown-clock')
    if (nowMs >= permit.expiresAtMs) return deny('expired')

    const reason = evidenceFailure(snapshot, permit.binding, ownerId)
    if (reason) return deny(reason)

    return {
      result: {
        kind: 'would-allow',
        decisionId,
        binding: pick(permit.binding, bindingFields),
        evaluatedAtMs: nowMs,
      },
      write: { ...permit, consumedAtMs: nowMs },
    }
  })
}
