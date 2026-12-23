import { test } from 'node:test';
import assert from 'node:assert/strict';
import { checkHook, parsePlan, turn, registeredHook } from './external.mjs';
import { spawn } from 'node:child_process';
import { checkServer, stdio, textResult } from './stdio.mjs';

const plan = steps => parsePlan({ repo: 'agent-code-toolkit', steps });
const file = 'tests/fixtures/similarity/orders.py';

test('somente operações estruturadas sobre checkouts e arquivos locais', () => {
  const steps = [{ op: 'head' }, { op: 'find', file, pattern: 'return $EXPR' }, { op: 'symbols', file }];
  assert.deepEqual(plan(steps).steps, steps);
  plan([{ op: 'symbols', file, name: 'missing_42' }]);
  assert.throws(() => plan([{ op: 'symbols', file, name: 'malicious("code")' }]));
  for (const bad of ['../orders.py', '/etc/passwd', '.git/a.py', 'x");bad.py', 'a//b.py']) {
    assert.throws(() => plan([{ op: 'symbols', file: bad }]));
  }
  for (const bad of [[], [{ op: 'shell' }], [{ op: 'head', cmd: 'id' }],
    [{ op: 'find', file }], [{ op: 'symbols', file, code: 'print(1)' }]]) {
    assert.throws(() => plan(bad));
  }
  assert.throws(() => parsePlan({ repo: '../outside', steps }));
});

test('MCP interrompe em caso de timeout, id incorreto, erro JSON-RPC ou EOF', async () => {
  for (const script of [
    'setInterval(()=>{},1000)',
    'console.log(JSON.stringify({jsonrpc:"2.0",id:9,result:{}}))',
    'console.log(JSON.stringify({jsonrpc:"2.0",id:1,error:{code:-32601}}))',
    'process.exit(0)',
  ]) {
    const child = spawn(process.execPath, ['-e', script]);
    let called = false;
    await assert.rejects(stdio(child, () => { called = true; }, 500));
    assert.equal(called, false);
    assert.ok(child.exitCode !== null || child.signalCode);
  }
});

test('MANTIS aceita só o comando restrito registrado e o JSON de aprovação', () => {
  const command = '/home/dev/.local/agent-code-toolkit/bin/mantis-guard --phase pre --format codex --restricted-shell /home/dev/.local/agent-code-toolkit/bin/toolkit-doctor';
  const reg = { PreToolUse: [{ matcher: '', hooks: [{ type: 'command', command, timeout: 15 }] }] };
  assert.equal(registeredHook(reg, 'PreToolUse').join(' '), command);
  assert.throws(() => registeredHook({}, 'PreToolUse'));
  reg.PreToolUse[0].hooks[0].command += ' && id';
  assert.throws(() => registeredHook(reg, 'PreToolUse'));
  checkHook('{}');
  for (const input of ['', 'null', '[]', '{"decision":"block"}', '{"continue":false}',
    '{"hookSpecificOutput":{"permissionDecision":"deny"}}', '{"systemMessage":"erro"}']) {
    assert.throws(() => checkHook(input));
  }
});

test('ordem, correlação e encerramento inclusive após falhas', async () => {
  for (const failure of [null, 'PreToolUse', 'tool', 'PostToolUse', 'Stop']) {
    const events = [];
    const record = name => {
      events.push(name);
      if (name === failure) throw Error(name);
    };
    const ids = [];
    const result = turn((event, payload) => {
      if (event !== 'Stop') ids.push(payload.tool_use_id);
      record(event);
    }, run => run('mcp__ast-grep__find_code', {}, () => record('tool')));
    if (failure) await assert.rejects(result);
    else await result;
    assert.deepEqual(events, failure === 'PreToolUse' ? ['PreToolUse', 'Stop']
      : ['PreToolUse', 'tool', 'PostToolUse', 'Stop']);
    assert.ok(ids[0] && ids.every(id => id === ids[0]));
  }
});

test('um bloqueio impede a próxima operação', async () => {
  const calls = [];
  await assert.rejects(turn(event => {
    if (event === 'PostToolUse') throw Error('block');
  }, async run => {
    await run('a', {}, () => calls.push('a'));
    await run('b', {}, () => calls.push('b'));
  }));
  assert.deepEqual(calls, ['a']);
});

test('MCP rejeita lançador divergente, servidor inativo, erro e conteúdo vazio', () => {
  const prefix = '/home/dev/.local/agent-code-toolkit';
  const entry = { name: 'serena', enabled: true, transport: { type: 'stdio', command: '/usr/bin/python3',
    args: ['-B', prefix + '/share/agent-code-toolkit/install/mcp_install.py', '_launch-tool', 'serena', prefix, 'agent'] } };
  checkServer('serena', entry);
  assert.throws(() => checkServer('ast-grep', entry));
  assert.throws(() => checkServer('serena', { ...entry, enabled: false }));
  entry.transport.args.push('extra');
  assert.throws(() => checkServer('serena', entry));
  const content = [{ type: 'text', text: 'ok' }];
  assert.deepEqual(textResult({ content }), ['ok']);
  const empty = { content: [], isError: false, structuredContent: { result: [] } };
  assert.deepEqual(textResult(empty, 'find_code'), []);
  assert.throws(() => textResult(empty, 'serena_repl'));
  assert.throws(() => textResult({ content: [] }, 'find_code'));
  for (const failed of [{ isError: true, content }, { content: [] }, {}, { content: [{}] }]) {
    assert.throws(() => textResult(failed));
  }
});

test('additional checkouts require an explicit safe name', async () => {
  const previous = process.env.TOOLKIT_READONLY_REPOS;
  try {
    process.env.TOOLKIT_READONLY_REPOS = 'sample-api ../outside .git /root';
    const extra = await import('./external.mjs?mounts');
    const steps = [{ op: 'head' }];
    assert.equal(extra.parsePlan({ repo: 'sample-api', steps }).repo, 'sample-api');
    for (const repo of ['unlisted', '../outside', '.git', '/root']) {
      assert.throws(() => extra.parsePlan({ repo, steps }));
    }
  } finally {
    if (previous === undefined) delete process.env.TOOLKIT_READONLY_REPOS;
    else process.env.TOOLKIT_READONLY_REPOS = previous;
  }
});
