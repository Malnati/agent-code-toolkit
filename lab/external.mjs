import { randomUUID } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, realpathSync,
  rmSync, statSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { prefix, withServer } from './stdio.mjs';

const doctor = prefix + '/bin/toolkit-doctor';
const phases = { PreToolUse: 'pre', PostToolUse: 'post', Stop: 'stop' };
const repos = ['agent-code-toolkit', ...(process.env.TOOLKIT_READONLY_REPOS || '')
  .split(' ').filter(name => /^[a-zA-Z0-9_-][a-zA-Z0-9_.-]*$/.test(name))];


export function parsePlan(plan) {
  if (!repos.includes(plan.repo) || Object.keys(plan).length !== 2 ||
      !Array.isArray(plan.steps) || !plan.steps.length || plan.steps.length > 12) {
    throw Error('Plano inválido');
  }
  for (const step of plan.steps) {
    if (step.op === 'head' && Object.keys(step).length === 1) continue;
    if (typeof step.file !== 'string' || step.file.length > 256 ||
        !/^(?:[\w-][\w.-]*\/)*[\w-][\w.-]*\.py$/.test(step.file)) throw Error('Arquivo inválido');
    if (step.op === 'symbols' && Object.keys(step).length === 2) continue;
    if (step.op === 'symbols' && Object.keys(step).length === 3 &&
        typeof step.name === 'string' && /^[a-zA-Z_]\w{0,127}$/.test(step.name)) continue;
    if (step.op === 'find' && Object.keys(step).length === 3 && typeof step.pattern === 'string' &&
        step.pattern.trim() && step.pattern.length <= 512 && !step.pattern.includes('\0')) continue;
    throw Error('Operação inválida');
  }
  return plan;
}

export function registeredHook(reg, event) {
  const groups = reg[event];
  const command = [prefix + '/bin/mantis-guard', '--phase', phases[event],
    '--format', 'codex', '--restricted-shell', doctor];
  const hook = groups?.[0]?.hooks?.[0];
  if (!Object.hasOwn(phases, event) || groups?.length !== 1 || groups[0].matcher !== '' ||
      groups[0].hooks.length !== 1 || hook.type !== 'command' || hook.command !== command.join(' ') ||
      hook.timeout !== 15 || hook.async || hook.enabled === false) throw Error('Hook incompatível');
  return command;
}

// The installed guard emits {} on success. Denials can also exit with status 0.
export function checkHook(raw) {
  const reply = JSON.parse(raw);
  if (!reply || typeof reply !== 'object' || Array.isArray(reply) || Object.keys(reply).length) {
    const detail = reply?.hookSpecificOutput;
    if (detail?.permissionDecision === 'deny') throw Error('deny');
    if (reply?.decision === 'block' && reply.reason?.includes('ls-lint')) throw Error('block:ls-lint');
    if (reply?.systemMessage?.includes('ls-lint')) throw Error('post:ls-lint');
    throw Error('Resposta MANTIS inválida');
  }
}

export function mantis(cwd, trace) {
  const reg = JSON.parse(readFileSync('/home/dev/.codex/hooks.json', 'utf8')).hooks;
  const session_id = randomUUID();
  for (const event of Object.keys(phases)) registeredHook(reg, event);
  return (event, data) => {
    const [file, ...args] = registeredHook(reg, event);
    const payload = { session_id, cwd, hook_event_name: event, ...data };
    try {
      const raw = execFileSync(file, args, { cwd, input: JSON.stringify(payload), timeout: 15000,
        killSignal: 'SIGKILL', stdio: ['pipe', 'pipe', 'ignore'] });
      checkHook(raw);
      trace({ event, tool: data.tool_name, status: 'pass', toolSuccess: data.tool_response?.success });
    } catch (error) {
      const reason = ['deny', 'block:ls-lint', 'post:ls-lint'].includes(error.message) ? error.message : 'failure';
      trace({ event, tool: data.tool_name, status: 'fail', reason });
      throw error;
    }
  };
}

export async function turn(hook, work) {
  const turn_id = randomUUID();
  async function run(tool_name, tool_input, perform) {
    const data = { turn_id, tool_use_id: randomUUID(), tool_name, tool_input };
    hook('PreToolUse', data);
    let tool_response = { success: false };
    try {
      const result = await perform();
      tool_response = { success: true, output: result };
      return result;
    } finally {
      hook('PostToolUse', { ...data, tool_response });
    }
  }
  try {
    return await work(run);
  } finally {
    hook('Stop', { turn_id, stop_hook_active: false });
  }
}

function shell(run, cwd, cmd) {
  return run('exec_command', { cmd }, () => {
    const [file, ...args] = cmd.split(' ');
    return execFileSync(file, args, { cwd, timeout: 60000, killSignal: 'SIGKILL',
      stdio: ['ignore', 'pipe', 'ignore'], encoding: 'utf8' }).trim();
  });
}

async function search(call, dir, pattern) {
  const data = await call('find_code', { project_folder: dir, language: 'python',
    pattern, output_format: 'json', max_results: 20 });
  if (data.length === 1 && data[0].trim() === 'No matches found') return [];
  return data.map(item => {
    const match = JSON.parse(item);
    const line = match.range.start.line;
    if (match.file !== join(dir, 'sample.py') || !Number.isInteger(line) || line < 0) {
      throw Error('Localização MCP inválida');
    }
    return line + 1;
  });
}

async function symbols(call, dir, name) {
  const [instructions] = await call('initial_instructions');
  const session = instructions.match(/session id is \x60(\w+)\x60/i)?.[1];
  if (!session) throw Error('Sessão Serena ausente');
  const [active] = await call('activate_project', { project: dir, session });
  if (!active.includes(dir) || !active.includes('python_basedpyright')) throw Error('Projeto inativo');
  const code = name
    ? 's.lsp.find_symbol(name_path_pattern=' + JSON.stringify(name) + ',relative_path="sample.py")'
    : 's.lsp.get_symbols_overview(relative_path="sample.py")';
  const [reply] = await call('serena_repl', { session, code });
  const result = JSON.parse(reply);
  if (name && Array.isArray(result)) return result;
  if (!result || typeof result !== 'object' || Array.isArray(result) ||
      !Object.values(result).every(Array.isArray)) throw Error('Símbolos inválidos');
  return result;
}

// A private, single-file project avoids registering the checkout or loading its LSP settings.
async function inspectFile(run, cwd, step) {
  const source = join(cwd, step.file);
  const stat = statSync(source);
  if (realpathSync(source) !== source || !stat.isFile() || stat.size > 1024 * 1024) {
    throw Error('Origem inválida');
  }
  const tmp = mkdtempSync('/home/dev/.cache/lab-');
  try {
    const dir = join(tmp, 'project');
    const home = join(tmp, 'serena');
    mkdirSync(dir);
    copyFileSync(source, join(dir, 'sample.py'));
    if (step.op === 'find') {
      return await withServer('ast-grep', dir, home, run, call => search(call, dir, step.pattern));
    }
    mkdirSync(home);
    writeFileSync(join(home, 'serena_config.yml'), [
      'projects: []', 'web_dashboard: false', 'gui_log_window: false', 'agent_interface: REPL',
      'ls_priorities:', '  python: 0', '  python_basedpyright: 3',
      'ls_specific_settings:', '  python_basedpyright:',
      '    ls_path: ' + prefix + '/bin/basedpyright-langserver', '',
    ].join('\n'));
    return await withServer('serena', dir, home, run, call => symbols(call, dir, step.name));
  } finally {
    rmSync(tmp, { recursive: true, force: true });
  }
}

export function execute(plan, trace) {
  const { repo, steps } = parsePlan(plan);
  const cwd = '/srv/workspaces/' + repo;
  if (realpathSync(cwd) !== cwd || !statSync(cwd + '/.git').isDirectory()) throw Error('Checkout inválido');
  return turn(mantis(cwd, trace), async run => {
    await shell(run, cwd, doctor);
    trace({ event: 'toolkit-doctor', status: 'pass' });
    const results = [];
    for (const step of steps) {
      const result = step.op === 'head' ? await shell(run, cwd, 'git rev-parse HEAD')
        : await inspectFile(run, cwd, step);
      results.push({ op: step.op, file: step.file, result });
    }
    return results;
  });
}
