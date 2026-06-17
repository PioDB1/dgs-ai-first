# Tech Lead — Exercício 2.2: Arquitetura de MCP do Projeto

**Ferramentas utilizadas:** Claude (arquitetura e política) + GitHub Copilot (script de health check)

---

## Entregável 1 — Documento de Arquitetura de MCP

### 1.1 Visão geral dos servers

O projeto utiliza **4 MCP servers** locais, todos sem dependência de serviços pagos ou externos. Cada server tem escopo mínimo conforme o princípio de least privilege.

| Server | Comando | Escopo | Modo | Consumido por |
|--------|---------|--------|------|---------------|
| `filesystem-rw` | npx | src, specs, skills, prompts | Leitura + Escrita | Copilot, Claude Code |
| `filesystem-ro` | npx | docs/novatech, data/retrieval-corpus | Somente leitura | Copilot, Claude Code |
| `git` | uvx | repositório local (histórico, diff, branches) | Leitura | Claude Code |
| `memory` | npx | grafo de decisões e linguagem ubíqua | Leitura + Escrita | Copilot, Claude Code |

> **Nota de instalação:** `uvx` (uv Python tool) é necessário para o server `git`. Instale com:
> ```
> pip install uv
> uv tool install mcp-server-git
> ```
> Sem uvx, o server `git` fica indisponível — o agente perde acesso ao histórico do repositório (ver seção 1.4 — Contingência).

---

### 1.2 Diagrama de conexões

```
┌────────────────────────────────────────────────────────┐
│                    AGENTES DE IA                       │
│         Claude Code          GitHub Copilot            │
└───────────┬─────────────────────────────┬──────────────┘
            │     MCP Protocol            │
    ┌───────┼─────────────────────────────┤
    │       │             │               │
    ▼       ▼             ▼               ▼
┌──────────────┐ ┌──────────────┐ ┌──────────────┐ ┌──────────────┐
│ filesystem   │ │ filesystem   │ │     git      │ │    memory    │
│    -rw       │ │    -ro       │ │   (uvx)      │ │   (npx)      │
│              │ │              │ │              │ │              │
│ src/         │ │ docs/        │ │ git log      │ │ decisões     │
│ specs/       │ │  novatech/   │ │ git diff     │ │ glossário    │
│ skills/      │ │ data/        │ │ git branch   │ │ ADR links    │
│ prompts/     │ │  retrieval-  │ │              │ │ contexto de  │
│              │ │  corpus/     │ │ read-only    │ │ sessão       │
│ ler + GRAVAR │ │ ler apenas   │ │              │ │ ler + gravar │
└──────────────┘ └──────────────┘ └──────────────┘ └──────────────┘
       ▲                 ▲
       │                 │
  [code, specs,    [documentação
   skills gerados]  de negócio da
                    NovaTech - fonte
                    de verdade]
```

**Separação `filesystem-rw` vs `filesystem-ro`:** o server `filesystem-ro` é uma instância separada do mesmo `@modelcontextprotocol/server-filesystem`, mas aponta exclusivamente para as fontes de negócio. A separação é o mecanismo de isolamento — um agente que usa apenas `filesystem-ro` não consegue escrever em `docs/novatech/` porque esse server não expõe as tools de escrita para as pastas de código. Reforço adicional: as instruções do AGENTS.md proíbem agentes de modificar `docs/novatech/` e `data/retrieval-corpus/` diretamente.

**Por que `docs/novatech/` e `data/retrieval-corpus/` são read-only:**
- `docs/novatech/`: documentação oficial da NovaTech — alterações devem vir de processo formal de atualização de documentos, não de agentes.
- `data/retrieval-corpus/`: chunks pré-processados — gerados pelo pipeline de ingestão, nunca editados manualmente.

---

### 1.3 Política de aprovação de novos servers

Nenhum novo MCP server pode ser adicionado ao `.mcp/mcp.json` sem aprovação do Tech Lead. O processo:

#### Passo 1 — Proposta (quem quer o server)

Abrir PR com:
- Entrada nova em `.mcp/mcp.json`
- Justificativa: qual necessidade do projeto não é coberta pelos servers atuais?
- Análise de escopo: quais paths/permissões são necessários e por quê (princípio do menor privilégio)
- Análise de risco: o server tem escrita habilitada? Acessa arquivos sensíveis (`.env`, segredos)?

#### Passo 2 — Revisão pelo Tech Lead

Checklist obrigatório antes de aprovar:

- [ ] O server é local e gratuito (sem token externo, sem conta de serviço)
- [ ] O escopo é mínimo — não expõe mais paths do que o necessário
- [ ] Fontes de negócio (`docs/novatech/`, `data/retrieval-corpus/`) estão em instância separada sem escrita
- [ ] Nenhum path contém `.env`, `node_modules`, `.git/config` ou outros arquivos sensíveis
- [ ] O health check passa com o novo server incluído
- [ ] O AGENTS.md foi atualizado descrevendo o que o novo server expõe e quem deve consumi-lo

#### Passo 3 — Ativação

- Merge do PR → server disponível para o time
- Comunicar ao time via canal de projeto qual server foi adicionado e para qual caso de uso

**Regra geral:** dúvida sobre escopo → escopo menor. É mais fácil ampliar depois do que revogar acesso que já foi usado.

---

### 1.4 Monitoramento

Como todos os servers são locais, o monitoramento é feito por **execução do health check**. Não há dashboard nem infraestrutura de monitoramento — o script `scripts/mcp-health-check.js` é o mecanismo.

#### Quando executar o health check

| Momento | Quem executa | Como |
|---------|-------------|------|
| Início de cada sessão de desenvolvimento | Dev / Tech Lead | `node scripts/mcp-health-check.js` |
| Antes de cada PR que altera `.mcp/mcp.json` | Autor do PR | Obrigatório — output incluso no PR |
| Quando um agente retornar resposta suspeita (hallucination) | Dev | Para confirmar se contexto estava íntegro |
| Após reinstalação do ambiente | Qualquer membro | — |

#### Sinais de que um server está com problema

| Sinal | Provável causa | Ação |
|-------|----------------|------|
| Agente não encontra arquivos que existem | `filesystem-rw` parou ou perdeu o path | Rodar health check |
| Agente usa informação desatualizada da NovaTech | `filesystem-ro` apontando path errado | Verificar paths no mcp.json |
| Agente não consegue consultar histórico | `uvx`/`git` server down | Instalar uvx ou ignorar server git temporariamente |
| Agente "inventa" contexto de sessão anterior | `memory` server reiniciado | Verificar se memory server está ativo; reinjetar contexto crítico manualmente |

---

### 1.5 Versionamento do `.mcp/mcp.json`

O arquivo `.mcp/mcp.json` é versionado no Git junto com o código do projeto. Isso garante que:

1. **Qualquer mudança de escopo é rastreável** — `git log .mcp/mcp.json` mostra quem mudou e quando.
2. **Rollback é trivial** — `git revert` restaura a configuração anterior em segundos.
3. **Onboarding é automático** — clonar o repo traz a configuração correta; novo membro só precisa instalar as dependências.

#### Regras de versionamento

- Nunca alterar `.mcp/mcp.json` diretamente em `main` — sempre via branch + PR.
- Antes de fazer merge de uma mudança de escopo: rodar health check e incluir o output no PR.
- Se uma mudança de escopo quebrar um workflow existente:
  1. Reverter imediatamente via `git revert`
  2. Criar issue documentando o conflito
  3. Redesenhar o escopo antes de tentar novamente

#### Proteção contra scope creep

Uma vez por sprint, o Tech Lead revisa o `.mcp/mcp.json` e verifica:
- Todos os paths ainda existem no repositório
- Nenhum path foi inadvertidamente expandido para incluir pastas sensíveis
- O escopo de cada server ainda corresponde à necessidade original que o criou

---

## Entregável 2 — Script de Health Check

> Arquivo: `scripts/mcp-health-check.js`
> Gerado com apoio do GitHub Copilot e validado com execução real.

### Lógica do script

O script lê `.mcp/mcp.json` e executa 4 categorias de verificação:

1. **Config:** mcp.json existe e é JSON válido
2. **Comandos:** `npx` e `uvx` disponíveis no PATH do sistema
3. **Por server:**
   - `filesystem-*`: cada path configurado existe e é listável
   - `git`: `.git` existe no repo; `git log` executa sem erro
   - `memory/everything`: apenas verifica que `npx` está disponível (sem path a verificar)
4. **Resumo:** contagem de checks pass/fail + instruções de correção

---

## Entregável 3 — Saída Real de Execução

**Comando executado:**
```
cd d:\Estudos\dgs-ai-first
node scripts/mcp-health-check.js
```

**Output (capturado em 2026-06-16):**

```
── 1. Configuração (.mcp/mcp.json) ─────────────────────────────
  ✓ mcp.json carregado — 4 server(s) definidos
    → servers: filesystem-rw, filesystem-ro, git, memory

── 2. Comandos disponíveis no sistema ──────────────────────────
  ✓ npx disponível
    → Node.js v20.18.1
  ⚠ uvx não disponível — servidor git requer uv
    → para instalar: pip install uv  &&  uv tool install mcp-server-git

── 3.1 Server: "filesystem-rw" ─────────────────────────────────
  ✓ comando 'npx' disponível
    modo: leitura/escrita  |  4 path(s) configurados
  ✓ path acessível: ./Prática 2 - V2/novatech-assistant/src  (6 itens)
    → primeiros itens: bot, functions, pipeline, ...
  ✓ path acessível: ./Prática 2 - V2/novatech-assistant/specs  (5 itens)
    → primeiros itens: feedback-api, painel-web, pipeline-ingestao, ...
  ✓ path acessível: ./Prática 2 - V2/novatech-assistant/skills  (3 itens)
    → primeiros itens: artifact, domain, foundation
  ✓ path acessível: ./Prática 2 - V2/novatech-assistant/prompts  (3 itens)
    → primeiros itens: eval, prompt-changelog.md, system-prompt.md

── 3.2 Server: "filesystem-ro" ─────────────────────────────────
  ✓ comando 'npx' disponível
    modo: somente-leitura  |  2 path(s) configurados
  ✓ path acessível: ./Prática 2 - V2/novatech-assistant/docs/novatech  (6 itens)
    → primeiros itens: FAQ-atendimento.md, POL-001-politica-devolucao.md, ...
  ✓ path acessível: ./Prática 2 - V2/novatech-assistant/data/retrieval-corpus  (2 itens)
    → primeiros itens: chunks-novatech.md, README.md

── 3.3 Server: "git" ───────────────────────────────────────────
  ✗ comando 'uvx' não disponível — server será ignorado
  ⚠ → git server desativado; instale uv para habilitar histórico de repo

── 3.4 Server: "memory" ────────────────────────────────────────
  ✓ comando 'npx' disponível
  ✓ server 'memory' usa npx — será iniciado sob demanda (sem path a verificar)
    → grafo persistente armazenado em memória local da sessão do agente

── 4. Resumo ───────────────────────────────────────────────────
  Total de checks : 13
  Passaram        : 12
  Falharam        : 1

  ⚠ Corrija os itens marcados com ✗ antes de iniciar uma sessão de desenvolvimento.
     Agentes NÃO devem ser usados com servers em falha — risco de alucinação por contexto incompleto.
```

### Interpretação dos resultados

| Server | Status | O que significa |
|--------|--------|-----------------|
| `filesystem-rw` | ✅ 5/5 checks | Copilot consegue ler e escrever código, specs, skills e prompts |
| `filesystem-ro` | ✅ 3/3 checks | Agentes conseguem ler documentação da NovaTech e chunks do corpus |
| `git` | ❌ 1 falha | `uvx` não instalado — agentes não têm acesso ao histórico git; funcionalidade degradada (ver plano de contingência) |
| `memory` | ✅ 2/2 checks | Grafo de memória disponível para persistir decisões e glossário |

**Ação imediata necessária:** instalar `uv` para habilitar o server `git`:
```bash
pip install uv
uv tool install mcp-server-git
# verificar:
node scripts/mcp-health-check.js
```

---

## Entregável 4 — Plano de Contingência

### Regra geral

> **Agente degradado com aviso explícito é sempre melhor que agente que alucina.**

Quando um server fica indisponível, o agente DEVE ser informado do contexto ausente antes de operar. Nunca deixar um agente inferir contexto que deveria vir de um server.

---

### Cenário 1 — `filesystem-rw` indisponível (path de código não encontrado)

**Causa:** path configurado não existe (pasta deletada, repo movido, nome alterado).

**Sintoma:** Copilot gera código sem conhecer os arquivos existentes → duplicação de lógica, imports quebrados, tipos inconsistentes.

**Mitigação:**
1. Rodar health check → identificar qual path falhou.
2. Se o path foi movido: atualizar `.mcp/mcp.json` via PR.
3. Se o path foi deletado acidentalmente: restaurar via `git checkout`.
4. **Não iniciar sessão de desenvolvimento com Copilot** até o path estar acessível.

**Instrução ao agente enquanto indisponível:**
```
AVISO: filesystem-rw indisponível — não tenho acesso ao código atual do repositório.
Todas as sugestões de código desta sessão são baseadas apenas no contexto da conversa,
não no estado real dos arquivos. Confirme cada sugestão manualmente antes de aplicar.
```

---

### Cenário 2 — `filesystem-ro` indisponível (documentação da NovaTech inacessível)

**Causa:** pasta `docs/novatech/` ou `data/retrieval-corpus/` ausente ou sem permissão de leitura.

**Sintoma:** Agente responde perguntas de domínio sem base documental → alto risco de hallucination sobre SLAs, prazos, regras de frete.

**Mitigação:**
1. **Nunca usar o agente para perguntas de domínio** enquanto `filesystem-ro` estiver down.
2. Restaurar acesso aos arquivos antes de continuar.
3. Se a pasta `docs/novatech/` foi excluída: restaurar do Anexo A ou do backup.

**Instrução ao agente enquanto indisponível:**
```
AVISO CRÍTICO: filesystem-ro indisponível — documentação da NovaTech não acessível.
NÃO responda perguntas sobre SLAs, prazos de devolução, regras de frete ou multiplicadores.
Para essas perguntas, responda: "Documentação indisponível — consulte o supervisor."
```

---

### Cenário 3 — `git` server indisponível (`uvx` não instalado)

**Causa:** `uvx` não instalado no sistema (situação atual no ambiente).

**Sintoma:** Agente não consegue consultar histórico, diffs ou branches — decisões de code review sem contexto de mudanças recentes.

**Mitigação:**
- **Impacto baixo:** o agente ainda funciona para geração de código (usa `filesystem-rw`).
- O dev faz queries git manualmente e injeta o contexto relevante na conversa com o agente.
- Instalar `uvx` resolve definitivamente.

**Instrução ao agente enquanto indisponível:**
```
AVISO: servidor git indisponível — não tenho acesso ao histórico do repositório.
Forneça manualmente o output de 'git log' ou 'git diff' quando contexto de histórico for relevante.
```

---

### Cenário 4 — `memory` server reiniciado (grafo de contexto perdido)

**Causa:** servidor memory é in-memory — reiniciar a sessão apaga o grafo.

**Sintoma:** Agente perde contexto de decisões e glossário acumulados na sessão anterior.

**Mitigação:**
- Antes de encerrar uma sessão importante: exportar as entidades críticas do grafo e salvar em `docs/adr/` ou em um arquivo de contexto na sessão seguinte.
- Manter o `AGENTS.md` atualizado com o glossário de linguagem ubíqua — isso reduz a dependência do memory server para termos de domínio estáveis.
- Para a próxima sessão: reinjetar o contexto crítico no início da conversa com o agente.

---

### Matriz de risco por server

| Server | Impacto se down | Urgência de correção | Workaround disponível |
|--------|----------------|----------------------|-----------------------|
| `filesystem-rw` | Alto — bloqueia geração de código consistente | Imediata | Não — parar uso do Copilot |
| `filesystem-ro` | Crítico — risco de hallucination sobre domínio | Imediata | Sim — injetar docs manualmente |
| `git` | Baixo — perde histórico, não bloqueia dev | Pode aguardar sprint | Sim — queries git manuais |
| `memory` | Médio — perde contexto de sessão | Próxima sessão | Sim — reinjetar contexto |
