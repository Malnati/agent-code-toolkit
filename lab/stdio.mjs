import { spawn, execFileSync } from 'node:child_process';
import { once } from 'node:events';
import { createInterface } from 'node:readline';
import { isDeepStrictEqual } from 'node:util';

export const prefix = '/home/dev/.local/agent-code-toolkit';

export function checkServer(name, entry) {
  const transport = entry.transport;
  const args = ['-B', prefix + '/share/agent-code-toolkit/install/mcp_install.py',
    '_launch-tool', name, prefix, 'agent'];
  if (!['ast-grep', 'serena'].includes(name) || entry.name !== name || entry.enabled !== true ||
      transport.type !== 'stdio' || transport.command !== '/usr/bin/python3' ||
      !isDeepStrictEqual(transport.args, args) || transport.cwd || transport.env ||
      transport.env_vars?.length || entry.enabled_tools || entry.disabled_tools?.length) {
    throw Error('Registro MCP incompatível');
  }
  return transport;
}

export function textResult(result, tool) {
  if (tool === 'find_code' && result.isError === false && isDeepStrictEqual(result.content, []) &&
      isDeepStrictEqual(result.structuredContent?.result, [])) return [];
  if (result.isError || !Array.isArray(result.content) || !result.content.length ||
      result.content.some(item => item.type !== 'text' || typeof item.text !== 'string' || !item.text.trim())) {
    throw Error('Resposta MCP inválida');
  }
  return result.content.map(item => item.text);
}

// One outstanding request per process. No sampling, elicitation or server-side requests.
export async function stdio(child, use, timeout = 60000) {
  const lines = createInterface({ input: child.stdout, crlfDelay: Infinity });
  const replies = lines[Symbol.asyncIterator]();
  const closed = once(child, 'close').catch(() => {});
  function abort() {
    child.kill('SIGKILL');
    child.stdout.destroy();
    lines.close();
  }
  child.stdin.on('error', abort);
  let id = 0;
  function send(message) {
    child.stdin.write(JSON.stringify({ jsonrpc: '2.0', ...message }) + '\n');
  }
  async function rpc(method, params = {}) {
    const timer = setTimeout(abort, timeout);
    try {
      send({ id: ++id, method, params });
      for (;;) {
        const { done, value } = await replies.next();
        if (done || value.length > 4 * 1024 * 1024) throw Error('Canal MCP indisponível');
        const msg = JSON.parse(value);
        if (msg.jsonrpc !== '2.0') throw Error('Protocolo inválido');
        if (msg.method && msg.id === undefined) continue;
        if (msg.id !== id || msg.method || msg.error || !msg.result) throw Error('Falha JSON-RPC');
        return msg.result;
      }
    } finally {
      clearTimeout(timer);
    }
  }
  try {
    const init = await rpc('initialize', { protocolVersion: '2025-03-26', capabilities: {},
      clientInfo: { name: 'toolkit-lab', version: '1.0' } });
    if (!init.serverInfo?.name || !init.capabilities?.tools) throw Error('MCP sem ferramentas');
    send({ method: 'notifications/initialized' });
    const { tools } = await rpc('tools/list');
    return await use(tools.map(tool => tool.name), rpc);
  } finally {
    child.stdin.end();
    const timer = setTimeout(abort, 2500);
    await closed;
    clearTimeout(timer);
    lines.close();
  }
}

export async function withServer(name, cwd, home, run, use) {
  const entry = JSON.parse(execFileSync(prefix + '/bin/codex', ['mcp', 'get', name, '--json'],
    { cwd: '/home/dev', timeout: 10000, stdio: ['ignore', 'pipe', 'ignore'] }));
  const { command, args } = checkServer(name, entry);
  const child = spawn(command, args, { cwd, env: { ...process.env, SERENA_HOME: home },
    stdio: ['pipe', 'pipe', 'ignore'] });
  return stdio(child, (tools, rpc) => use(async (tool, args) => {
    if (!tools.includes(tool)) throw Error('Ferramenta MCP ausente');
    return run('mcp__' + name + '__' + tool, args, async () =>
      textResult(await rpc('tools/call', { name: tool, arguments: args }), tool));
  }));
}
