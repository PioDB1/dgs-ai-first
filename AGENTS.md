# AGENTS.md — NovaTech Assistant

> Constitution do projeto. Todo agente de IA (Copilot, Claude Code) lê este arquivo antes de gerar qualquer artefato.
> As seções de Product Rules, Testing Standards e Project Management são preenchidas pelos papéis respectivos (PS, QA, DM).

---

## Project Overview

NovaTech Assistant é um assistente de atendimento ao cliente para a empresa de logística NovaTech. Responde a dúvidas de atendentes sobre SLAs, política de devolução e cálculo de frete, operando sobre uma base de 847 documentos indexados via pipeline de RAG (Azure AI Search + Azure OpenAI GPT-4o).

**Módulos do projeto:**

| Módulo | Diretório | Descrição |
|--------|-----------|-----------|
| `pipeline-ingestao` | `src/pipeline/` | Extrai, chunka, embeda e indexa documentos |
| `query-endpoint` | `src/functions/query/` | API de consulta — POST /api/query |
| `feedback-api` | `src/functions/feedback/` | Atendentes reportam respostas incorretas |
| `teams-bot` | `src/bot/` | Interface conversacional no Microsoft Teams |
| `painel-web` | `src/web/` | Dashboard de métricas e histórico (React) |

**Specs SDD:** cada módulo tem `specs/<slug>/requirements.md`, `plan.md`, `tasks.md`.

**Repositório:** local (`novatech-assistant`) — nesta fase não há remoto nem GitHub necessários.

---

## Tech Stack & Architecture

### Stack obrigatória

| Camada | Tecnologia | Restrição |
|--------|-----------|-----------|
| Linguagem | TypeScript | `strict: true` — nunca desativar |
| Serverless | Azure Functions v4 | API `app.http(...)` — nunca a API v3 |
| Validação | Zod | obrigatório em todo input/output de API |
| Logging | pino (`src/shared/logger.ts`) | `console.log` é proibido |
| Testes | Vitest | — |
| Mock HTTP | msw (Mock Service Worker) | para APIs externas em testes |
| Frontend | React | `src/web/` |
| Infraestrutura | Bicep | `/infra/` — estado narrativo nesta fase |
| LLM | Azure OpenAI — GPT-4o | deployment via `AZURE_OPENAI_DEPLOYMENT_NAME` |
| Busca vetorial | Azure AI Search | index via `AZURE_SEARCH_INDEX_NAME` |

### Arquitetura dos 4 componentes

```
[1] Pipeline de Ingestão
        ↓ indexa documentos
[2] API do Assistente (Azure Functions)
        ↑ consome         ↑ consome
[3] Bot do Teams    [4] Painel Web (React)
```

Cada componente é independente — não importar código de `src/bot/` dentro de `src/functions/` ou vice-versa. Código compartilhado vive exclusivamente em `src/shared/`.

### Regras de gerenciamento de contexto — ADR-0002

**APLIQUE estas regras em todo código que monta o contexto da chamada ao LLM (`src/services/prompt-builder.ts`).**

**Orçamento por query: 16.000 tokens total. NUNCA exceder.**

| Parte | Tipo | Limite |
|-------|------|--------|
| System prompt | Estático | ≤ 2.000 tokens |
| Metadados do cliente (tier, histórico do chamado) | Dinâmico | ≤ 300 tokens |
| Chunks recuperados | Dinâmico | ≤ 8.000 tokens |
| Histórico de conversa (janela deslizante) | Dinâmico | ≤ 4.000 tokens |
| Pergunta atual | Dinâmico | ≤ 200 tokens |

**Regras de retrieval:**
1. Buscar top-10 chunks por similaridade vetorial.
2. Aplicar reranker (cross-encoder) para selecionar os top-5 finais.
3. Os 5 chunks finais DEVEM ser posicionados: chunk de maior score = primeiro; chunk de segundo maior score = último; demais no meio. Isso mitiga o efeito *lost in the middle*.

**Histórico de conversa:**
- Janela deslizante de 4.000 tokens — incluir apenas as últimas N mensagens que caibam no limite.
- Mensagens além do limite: descartadas do contexto, mantidas em log de auditoria.
- Chunks SEMPRE buscados pela pergunta atual — nunca pelo histórico completo.

### Tratamento de documentos contraditórios — ADR-0003

**APLIQUE no pipeline de ingestão (`src/pipeline/indexer.ts`).**

1. Todo documento indexado DEVE ter os metadados: `documento_id`, `versao`, `data_vigencia`, `status`.
2. `status` aceita exatamente três valores: `"vigente"`, `"obsoleto"`, `"em_revisao"`.
3. APENAS documentos com `status === "vigente"` são indexados no Azure AI Search.
4. Documentos com `status === "obsoleto"` são arquivados em storage separado — nunca no índice.
5. NUNCA indexar documento sem `status` explícito — rejeitar na validação de ingestão.

---

## Coding Standards

### TypeScript

- `strict: true` em `tsconfig.json` — **obrigatório, nunca remover nem sobrescrever**.
- Prefira **named exports**; default exports apenas para componentes React de página.
- Tipos de domínio (entidades, enums) ficam em `src/shared/types.ts`.
- Derive tipos TypeScript dos schemas Zod com `z.infer<typeof Schema>` — nunca duplique definições.
- Imports: use os path aliases configurados em `tsconfig.json` (ex: `@shared/`, `@services/`).
- Nomenclatura: `camelCase` para variáveis/funções; `PascalCase` para tipos/interfaces/componentes; `SCREAMING_SNAKE_CASE` para constantes de configuração.

### Validação com Zod

- **SEMPRE** valide o request body de toda Azure Function com Zod antes de qualquer processamento.
- **SEMPRE** valide o response antes de retornar ao cliente.
- Schemas Zod DEVEM ficar em `validator.ts` dentro da pasta da função (ex: `src/functions/query/validator.ts`).
- Nunca passe dados não-validados para serviços em `src/services/`.

### Logging com pino

- **PROIBIDO: `console.log`, `console.error`, `console.warn`, `console.debug`** em qualquer arquivo.
- Use exclusivamente o logger de `src/shared/logger.ts`.
- Crie child loggers com contexto: `const log = logger.child({ requestId, module: 'query' })`.
- Todo log de erro DEVE incluir: `{ err, requestId, context }`.
- Todo log de request DEVE incluir: `{ requestId, method, path, statusCode, durationMs }`.
- Nível de log: `"info"` em produção, `"debug"` em desenvolvimento (controlado via `LOG_LEVEL` env var).

### Azure Functions v4

- Use a **API v4**: `app.http('nomeDaFuncao', { methods: [...], handler })` registrada no arquivo principal.
- **NUNCA use** a API v3 (`AzureFunction`, `Context`, `context.res = ...`).
- Todo handler DEVE gerar um `requestId` (UUID) no início e propagá-lo em todos os logs.
- Retorne sempre `HttpResponseInit` com `{ status, body, headers: { 'Content-Type': 'application/json' } }`.
- Schema de erro obrigatório para respostas 4xx/5xx:
  ```typescript
  { error: { code: string; message: string; requestId: string } }
  ```
- **NUNCA** exponha stack traces em respostas de API — logue internamente, retorne apenas `requestId`.

### Error Handling

- Custom errors DEVEM estender as classes de `src/shared/errors.ts` (ex: `ValidationError`, `SearchError`, `CompletionError`).
- Toda chamada a serviços externos (Azure OpenAI, Azure AI Search) DEVE usar retry com exponential backoff:
  - 3 tentativas máximo
  - Base: 1 segundo
  - Máximo: 8 segundos
  - Jitter aleatório para evitar thundering herd
- Erros de validação (Zod) → HTTP 400 com `code: "VALIDATION_ERROR"`.
- Erros de serviços externos → HTTP 502 com `code: "UPSTREAM_ERROR"`.
- Erros inesperados → HTTP 500 com `code: "INTERNAL_ERROR"`.

### Commits

- **Conventional Commits obrigatório**: `type(scope): description` — em inglês.
- Types permitidos: `feat`, `fix`, `refactor`, `test`, `docs`, `chore`, `perf`.
- Scopes obrigatórios (use o slug do módulo afetado):
  - `query-endpoint`, `pipeline`, `feedback-api`, `teams-bot`, `painel-web`, `shared`, `infra`, `specs`
- Exemplos válidos:
  ```
  feat(query-endpoint): add reranking step to top-5 chunk selection
  fix(pipeline): reject documents without explicit vigencia status
  test(query-endpoint): add integration test for hazmat devolucao guardrail
  docs(specs): add plan.md for feedback-api module
  ```

### Branch Strategy

- Feature branches: `feature/<scope>/<slug>` (ex: `feature/query-endpoint/add-reranker`)
- Branch principal: `main` — nunca comitar diretamente.
- **Nesta fase não há remoto.** "Abrir PR" = criar a branch + escrever `docs/pull-requests/PR-NNNN.md` com: objetivo, mudanças, checklist de validation gates. Revisão simulada localmente.

### System Prompt

- System prompt principal vive em `/prompts/system-prompt.md` — versionado via Git.
- O código em `src/services/prompt-builder.ts` lê o prompt do arquivo em runtime — **NUNCA** hardcode o prompt no código.
- Toda alteração no prompt DEVE ser registrada em `/prompts/prompt-changelog.md` com: data, autor, motivo, resultado esperado.

---

## Product Rules & Guardrails (Product Specialist)
<!-- TODO (Product Specialist — Ex. 2.3) -->

---

## Testing Standards (QA)
<!-- TODO (QA — Ex. 2.1) -->

---

## Project Management Rules (Delivery Manager)
<!-- TODO (Delivery Manager — Ex. 2.3) -->

---

## Build & Deploy

### Comandos locais

```bash
npm install            # instalar dependências
npm run build          # compilar TypeScript
npm test               # rodar todos os testes (Vitest)
npm run test:coverage  # rodar testes com relatório de cobertura
npm run lint           # ESLint + Prettier check
npm run typecheck      # verificação de tipos sem build
```

### CI Pipeline (`.github/workflows/ci.yml`)

Roda em todo push para qualquer branch. Passos em ordem obrigatória — qualquer falha bloqueia:

1. `npm run typecheck` — erros de tipo bloqueiam tudo.
2. `npm run lint` — violations de lint bloqueiam tudo.
3. `npm test` — falha de teste bloqueia tudo.
4. Verificar cobertura ≥ 80% de linhas (Vitest coverage).
5. `npm run build` — build de produção.

### CD Pipeline (`.github/workflows/cd.yml`)

- **Staging:** deploy automático em merge para `main` (quando houver remoto configurado).
- **Produção:** deploy manual com aprovação explícita — **nunca automático**.
- Nesta fase não há remoto nem Azure provisionado; CD existe como estado narrativo.

### Variáveis de ambiente

- **NUNCA commitar `.env` ou segredos** — `.env.local` está no `.gitignore`.
- Variáveis obrigatórias para o `query-endpoint`:

  | Variável | Descrição |
  |----------|-----------|
  | `AZURE_OPENAI_ENDPOINT` | URL do recurso Azure OpenAI |
  | `AZURE_OPENAI_API_KEY` | Chave da API |
  | `AZURE_OPENAI_DEPLOYMENT_NAME` | Nome do deployment GPT-4o |
  | `AZURE_SEARCH_ENDPOINT` | URL do Azure AI Search |
  | `AZURE_SEARCH_API_KEY` | Chave da API de busca |
  | `AZURE_SEARCH_INDEX_NAME` | Nome do índice de documentos |
  | `LOG_LEVEL` | Nível de log (`"info"` em prod, `"debug"` em dev) |

- Em produção: use Azure Key Vault — nunca variáveis de ambiente diretas.
- Em desenvolvimento: use `.env.local` (ignorado pelo `.gitignore`).

### Infraestrutura (Bicep)

- Definições em `/infra/` — nunca provisionar infraestrutura manualmente.
- Ambientes: `dev`, `staging`, `prod` — cada um com `infra/parameters/<env>.bicepparam`.
- Nenhum recurso Azure é provisionado nesta fase — as definições Bicep existem como estado narrativo.
