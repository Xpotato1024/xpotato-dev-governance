import assert from 'node:assert/strict'
import test from 'node:test'
import { execFileSync } from 'node:child_process'
import { mkdtempSync, mkdirSync, writeFileSync, rmSync, existsSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const packageRoot = fileURLToPath(new URL('../', import.meta.url))

test('packed artifact installs and exposes only its reference API without Hub or network', { timeout: 25_000 }, () => {
  const npm = process.env.npm_execpath
  assert.ok(npm, 'run via npm run test:pack')
  const root = mkdtempSync(join(tmpdir(), 'xdg-pack-'))
  const run = (args, cwd) => execFileSync(process.execPath, [npm, ...args], {
    cwd, encoding: 'utf8', timeout: 20_000,
    env: { ...process.env, npm_config_offline: 'true' }
  })
  try {
    const metadata = JSON.parse(run(['pack', '--json', '--ignore-scripts', '--pack-destination', root], packageRoot))[0]
    assert.equal(metadata.name, '@xpotato/xdg-core')
    const paths = metadata.files.map(file => file.path)
    assert.ok(paths.includes('src/index.mjs'))
    assert.ok(paths.includes('licenses/hub/LICENSE'))
    assert.ok(paths.includes('licenses/hub/NOTICE'))
    assert.ok(paths.includes('PROVENANCE.json'))
    assert.ok(!paths.some(path => path.startsWith('src/internal/') || path.startsWith('test/')))
    const consumer = join(root, 'consumer')
    mkdirSync(consumer)
    writeFileSync(join(consumer, 'package.json'), JSON.stringify({
      name: 'xdg-consumer-fixture', private: true, type: 'module'
    }))
    run(['install', '--offline', '--ignore-scripts', '--no-audit', '--no-fund', join(root, metadata.filename)], consumer)
    assert.ok(existsSync(join(consumer, 'node_modules', '@xpotato', 'xdg-core', 'src', 'index.mjs')))
    const script = [
      "import assert from 'node:assert/strict'",
      "import * as core from '@xpotato/xdg-core'",
      "assert.equal(typeof core.classifyDelegatedExecutionEvidence, 'function')",
      "assert.equal(typeof core.adviseAssignments, 'function')",
      "assert.equal(core.evaluateReviewEvidence(null, {}, 'owner').permissionGranted, false)",
      "assert.equal('recordApproval' in core, false)",
      "assert.equal('evaluateShadow' in core, false)",
      "await assert.rejects(import('@xpotato/xdg-core/src/internal/shadow-permit.mjs'), { code: 'ERR_PACKAGE_PATH_NOT_EXPORTED' })"
    ].join('\n')
    writeFileSync(join(consumer, 'smoke.mjs'), script)
    execFileSync(process.execPath, ['smoke.mjs'], { cwd: consumer, timeout: 5000, stdio: 'pipe' })
  } finally {
    rmSync(root, { recursive: true, force: true })
  }
})
