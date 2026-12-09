import assert from 'node:assert/strict'
import test from 'node:test'
import * as core from '@xpotato/xdg-core'

const expected = {
  repositoryId: 'repo', pullRequestId: 'pr', baseRef: 'refs/heads/main',
  baseSha: 'a'.repeat(40), headSha: 'b'.repeat(40),
  policyId: 'policy', evidenceId: 'evidence', dependenciesId: 'deps'
}
function fixture() {
  return {
    ownerId: 'owner', binding: { ...expected },
    policy: {
      ciScope: { verified: true, kind: 'verified-required', baseSha: expected.baseSha },
      requiredChecks: [{ id: 'test', ciType: 'workflow' }],
      requiredApprovalIds: ['review'], requiredDependencyIds: []
    },
    ciTypeProofs: [{ kind: 'checked-in-ci-type', verified: true, baseSha: expected.baseSha,
      path: '.github/workflows/test.yml', ciType: 'workflow' }],
    checks: [{ id: 'test', ciType: 'workflow', headSha: expected.headSha, verified: true,
      conclusion: 'success', testedEvidence: { kind: 'tested-merge', verified: true,
        repositoryId: expected.repositoryId, baseSha: expected.baseSha,
        headSha: expected.headSha, testedSha: 'c'.repeat(40) } }],
    approvals: [{ id: 'review', decision: 'approve', actionable: true,
      verified: true, headSha: expected.headSha }],
    dependencies: []
  }
}

test('public API exposes assessment only, not transactional permit or dispatch', () => {
  assert.equal(typeof core.classifyDelegatedExecutionEvidence, 'function')
  assert.equal(typeof core.adviseAssignments, 'function')
  assert.equal(typeof core.evaluateReviewEvidence, 'function')
  assert.equal('recordApproval' in core, false)
  assert.equal('evaluateShadow' in core, false)
})

test('complete CI evidence is eligible for review, never permission', () => {
  const snapshot = fixture()
  const before = structuredClone(snapshot)
  assert.deepEqual(core.evaluateReviewEvidence(snapshot, expected, 'owner'),
    { status: 'eligible-for-review', reason: null, permissionGranted: false })
  assert.deepEqual(snapshot, before)
})

test('missing policy is not equivalent to zero required checks', () => {
  const snapshot = fixture()
  delete snapshot.policy.ciScope
  assert.deepEqual(core.evaluateReviewEvidence(snapshot, expected, 'owner'),
    { status: 'blocked', reason: 'unknown-ci', permissionGranted: false })
})

test('old merge proof and changed head are rejected', () => {
  const snapshot = fixture()
  snapshot.checks[0].testedEvidence.headSha = 'd'.repeat(40)
  assert.equal(core.evaluateReviewEvidence(snapshot, expected, 'owner').reason, 'unverified-checks')
  assert.equal(core.evaluateReviewEvidence(snapshot, { ...expected, headSha: 'd'.repeat(40) }, 'owner').reason, 'stale-revision')
})

test('missing or invalid authority binding fails closed', () => {
  assert.equal(core.evaluateReviewEvidence(fixture(), {}, 'owner').reason, 'invalid-binding')
  assert.equal(core.evaluateReviewEvidence(null, expected, 'owner').reason, 'unknown-evidence')
  assert.equal(core.evaluateReviewEvidence(fixture(), expected, 'other-owner').reason, 'wrong-scope')
})
