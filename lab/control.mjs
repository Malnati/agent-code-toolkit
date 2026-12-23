import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { copyFileSync, existsSync, mkdtempSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { execute, mantis, turn } from './external.mjs';

const trace = event => console.error(JSON.stringify(event));

async function input() {
  let text = '';
  process.stdin.setEncoding('utf8');
  for await (const chunk of process.stdin) {
    text += chunk;
    if (text.length > 16384) throw Error('Plano grande demais');
  }
  return JSON.parse(text);
}

// Only this private fixture receives edits. No user-supplied command or patch.
async function checkPolicy() {
  const cwd = mkdtempSync('/home/dev/.cache/lab-mantis-');
  try {
    const git = (...args) => execFileSync('/usr/bin/git', args, { cwd, stdio: 'ignore' });
    git('init', '-q');
    copyFileSync('packages/mantis-guard/templates/mantis-docs/.ls-lint.yml', cwd + '/.ls-lint.yml');
    git('add', '.ls-lint.yml');
    git('-c', 'user.name=Lab', '-c', 'user.email=lab@example.invalid', 'commit', '-qm', 'fixture');
    const failures = [];
    const hook = mantis(cwd, event => {
      if (event.status === 'fail') failures.push([event.event, event.reason]);
      trace({ ...event, fixture: true });
    });
    let executed = false;
    await assert.rejects(turn(hook, run =>
      run('exec_command', { cmd: 'ast-grep run -p "$X" orders.py' }, () => { executed = true; })), /^Error: deny$/);
    assert.equal(executed, false);
    const bad = cwd + '/BadName.md';
    const good = cwd + '/bad-name.md';
    const create = '*** Begin Patch\n*** Add File: BadName.md\n+Example\n*** End Patch';
    await assert.rejects(turn(hook, run => run('apply_patch', { patch: create }, () => {
      writeFileSync(bad, 'Example\n', { flag: 'wx' });
      return 'Success. Updated the following files:\nA BadName.md';
    })), /^Error: block:ls-lint$/);
    assert.deepEqual(failures, [
      ['PreToolUse', 'deny'], ['PostToolUse', 'post:ls-lint'], ['Stop', 'block:ls-lint'],
    ]);
    const move = '*** Begin Patch\n*** Update File: BadName.md\n*** Move to: bad-name.md\n@@\n Example\n*** End Patch';
    await turn(hook, run => run('apply_patch', { patch: move }, () => {
      renameSync(bad, good);
      return 'Success. Updated the following files:\nA bad-name.md\nD BadName.md';
    }));
    assert.equal(readFileSync(good, 'utf8'), 'Example\n');
  } finally {
    rmSync(cwd, { force: true, recursive: true });
  }
}

async function validate() {
  const plan = JSON.parse(readFileSync(new URL('./diagnostic.json', import.meta.url)));
  const events = [];
  const results = await execute(plan, event => { events.push(event); trace(event); });
  assert.ok(events.every(e => e.status === 'pass' && (e.event !== 'PostToolUse' || e.toolSuccess)));
  assert.match(results[0].result, /^[a-f0-9]{40}$/);
  assert.deepEqual(results[1].result, [11, 20]);
  assert.deepEqual(results[2].result, []);
  assert.deepEqual(results[3].result.Function, ['process_order', 'format_receipt']);
  assert.deepEqual(results[4].result, []);
  const serena = ['mcp__serena__initial_instructions', 'mcp__serena__activate_project', 'mcp__serena__serena_repl'];
  const tools = ['exec_command', 'exec_command', 'mcp__ast-grep__find_code', 'mcp__ast-grep__find_code',
    ...serena, ...serena];
  assert.deepEqual(events.filter(e => e.event !== 'toolkit-doctor').map(e => [e.event, e.tool]), [
    ...tools.flatMap(tool => [['PreToolUse', tool], ['PostToolUse', tool]]), ['Stop', undefined],
  ]);
  await checkPolicy();
  return results;
}

try {
  assert.equal(process.getuid(), 1000);
  assert.equal(process.getgid(), 1000);
  assert.equal(process.env.CODEX_HOME, '/home/dev/.codex');
  assert.equal(process.cwd(), '/srv/workspaces/agent-code-toolkit');
  assert.ok(!existsSync('/var/run/docker.sock'));
  const status = readFileSync('/proc/self/status', 'utf8');
  assert.match(status, /^CapEff:\s+0+$/m);
  assert.match(status, /^NoNewPrivs:\s+1$/m);
  const mode = process.argv[2];
  assert.ok(['lab-validate', 'lab-exec'].includes(mode));
  const results = mode === 'lab-validate' ? await validate() : await execute(await input(), trace);
  console.log(JSON.stringify({ mode, status: 'pass', results }));
} catch {
  console.error('[ERRO] Execução interrompida. Próximo passo: confira o plano, os eventos e make lab-doctor.');
  process.exitCode = 1;
}
