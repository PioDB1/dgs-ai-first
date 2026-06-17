#!/usr/bin/env node
/**
 * MCP Health Check — NovaTech Assistant
 *
 * Verifica que cada server configurado em .mcp/mcp.json está acessível:
 *   - Comando disponível (npx / uvx)
 *   - Paths do filesystem existem e são legíveis
 *   - Repositório git válido
 *
 * Uso: node scripts/mcp-health-check.js
 * Exit 0 = todos os checks passaram
 * Exit 1 = ao menos um check falhou (servidor não deve ser usado)
 */

const fs = require('fs');
const path = require('path');
const { execSync } = require('child_process');

// ── ANSI colors ──────────────────────────────────────────
const G = '\x1b[32m';   // green
const R = '\x1b[31m';   // red
const Y = '\x1b[33m';   // yellow
const B = '\x1b[1m';    // bold
const X = '\x1b[0m';    // reset

let passed = 0;
let failed = 0;

function pass(msg)   { console.log(`  ${G}✓${X} ${msg}`); passed++; }
function fail(msg)   { console.log(`  ${R}✗${X} ${msg}`); failed++; }
function warn(msg)   { console.log(`  ${Y}⚠${X} ${msg}`); }
function header(msg) { console.log(`\n${B}${msg}${X}`); }
function info(msg)   { console.log(`    ${msg}`); }

// ── Base paths ───────────────────────────────────────────
const BASE        = path.resolve(__dirname, '..');
const CONFIG_PATH = path.join(BASE, '.mcp', 'mcp.json');

// ── Helpers ──────────────────────────────────────────────
function commandAvailable(cmd) {
  try {
    execSync(process.platform === 'win32' ? `where ${cmd}` : `which ${cmd}`, { stdio: 'pipe' });
    return true;
  } catch {
    return false;
  }
}

function checkPathAccess(relPath) {
  const abs = path.resolve(BASE, relPath);
  if (!fs.existsSync(abs)) {
    fail(`path não encontrado: ${relPath}`);
    info(`→ caminho absoluto verificado: ${abs}`);
    return false;
  }
  try {
    const items = fs.readdirSync(abs);
    pass(`path acessível: ${relPath}  (${items.length} itens)`);
    if (items.length > 0) {
      info(`→ primeiros itens: ${items.slice(0, 3).join(', ')}${items.length > 3 ? ', ...' : ''}`);
    }
    return true;
  } catch (e) {
    fail(`sem permissão de leitura: ${relPath}`);
    return false;
  }
}

// ── 1. Config ────────────────────────────────────────────
header('── 1. Configuração (.mcp/mcp.json) ─────────────────────────────');
if (!fs.existsSync(CONFIG_PATH)) {
  fail(`mcp.json não encontrado em: ${CONFIG_PATH}`);
  process.exit(1);
}

let config;
try {
  config = JSON.parse(fs.readFileSync(CONFIG_PATH, 'utf8'));
  pass(`mcp.json carregado — ${Object.keys(config.mcpServers).length} server(s) definidos`);
  info(`→ servers: ${Object.keys(config.mcpServers).join(', ')}`);
} catch (e) {
  fail(`mcp.json inválido (JSON parse error): ${e.message}`);
  process.exit(1);
}

// ── 2. Comandos ──────────────────────────────────────────
header('── 2. Comandos disponíveis no sistema ──────────────────────────');
const npxOk = commandAvailable('npx');
const uvxOk = commandAvailable('uvx');

if (npxOk) {
  pass('npx disponível');
  try {
    const v = execSync('node --version', { stdio: 'pipe' }).toString().trim();
    info(`→ Node.js ${v}`);
  } catch {}
} else {
  fail('npx não encontrado — instale Node.js (https://nodejs.org)');
}

if (uvxOk) {
  pass('uvx disponível');
} else {
  warn('uvx não disponível — servidor git requer uv');
  info('→ para instalar: pip install uv  &&  uv tool install mcp-server-git');
}

// ── 3. Por servidor ──────────────────────────────────────
const servers = config.mcpServers;
let serverIndex = 0;

for (const [name, serverConfig] of Object.entries(servers)) {
  serverIndex++;
  header(`── 3.${serverIndex} Server: "${name}" ────────────────────────────────────`);

  const cmd  = serverConfig.command;
  const args = serverConfig.args || [];

  // Command availability
  const cmdOk = cmd === 'npx' ? npxOk : cmd === 'uvx' ? uvxOk : commandAvailable(cmd);
  if (cmdOk) {
    pass(`comando '${cmd}' disponível`);
  } else {
    fail(`comando '${cmd}' não disponível — server será ignorado`);
    if (cmd === 'uvx') {
      warn(`→ git server desativado; instale uv para habilitar histórico de repo`);
    }
    continue;
  }

  // ── filesystem servers: verificar cada path ──
  if (name.startsWith('filesystem')) {
    const pkgIdx = args.findIndex(a => a.startsWith('@'));
    const fsPaths = pkgIdx >= 0 ? args.slice(pkgIdx + 1) : args.filter(a => a !== '-y');

    if (fsPaths.length === 0) {
      warn('nenhum path configurado para este filesystem server');
    } else {
      const label = name === 'filesystem-rw' ? 'leitura/escrita' : 'somente-leitura';
      info(`modo: ${label}  |  ${fsPaths.length} path(s) configurados`);
      for (const p of fsPaths) {
        checkPathAccess(p);
      }
    }
  }

  // ── git server: verificar repositório ──
  if (name === 'git') {
    const repoIdx = args.indexOf('--repository');
    const repoArg = repoIdx >= 0 ? args[repoIdx + 1] : '.';
    const repoPath = path.resolve(BASE, repoArg);
    const gitDir   = path.join(repoPath, '.git');

    if (fs.existsSync(gitDir)) {
      pass(`repositório git encontrado: ${repoPath}`);
      try {
        const log = execSync('git log --oneline -3', { cwd: repoPath, stdio: 'pipe' }).toString().trim();
        pass('git log executado com sucesso');
        log.split('\n').forEach(l => info(`→ ${l}`));
      } catch (e) {
        fail(`git log falhou: ${e.message}`);
      }
    } else {
      fail(`diretório .git não encontrado em: ${repoPath}`);
    }
  }

  // ── memory / everything: apenas verificar que o comando existe ──
  if (name === 'memory' || name === 'everything') {
    pass(`server '${name}' usa npx — será iniciado sob demanda (sem path a verificar)`);
    info('→ grafo persistente armazenado em memória local da sessão do agente');
  }
}

// ── 4. Resumo ────────────────────────────────────────────
header('── 4. Resumo ────────────────────────────────────────────────────');
console.log(`  Total de checks : ${passed + failed}`);
console.log(`  ${G}Passaram        : ${passed}${X}`);
console.log(`  ${R}Falharam        : ${failed}${X}`);

if (failed > 0) {
  console.log(`\n  ${Y}⚠  Corrija os itens marcados com ✗ antes de iniciar uma sessão de desenvolvimento.${X}`);
  console.log(`  ${Y}   Agentes NÃO devem ser usados com servers em falha — risco de alucinação por contexto incompleto.${X}\n`);
  process.exit(1);
} else {
  console.log(`\n  ${G}✓  Todos os checks passaram — ambiente pronto para uso dos MCP servers.${X}\n`);
  process.exit(0);
}
