# SKILL: azure-functions-endpoint

**Nível:** Domain  
**Versão:** 2.0  
**Criado por:** Tech Lead  
**Consumido por:** Desenvolvedores (pleno, sênior) + GitHub Copilot + Claude Code

---

## Quando usar esta skill

Use esta skill sempre que for criar ou modificar um **HTTP endpoint como Azure Function** neste projeto. Isso inclui:

- Novo endpoint em `src/functions/<módulo>/handler.ts`
- Modificação de handler existente
- Criação de endpoint de health check, feedback, ou qualquer outro trigger HTTP

**Frase-ativação para agentes:**
> "Crie um endpoint Azure Function para [funcionalidade]"
> "Implemente o handler do [módulo]"
> "Adicione um HTTP trigger para [ação]"

---

## Dependências — leia antes desta skill

Esta skill pressupõe conhecimento de:

1. **`foundation/typescript-conventions.md`** — nomenclatura, exports, imports, path aliases
2. **`foundation/error-handling.md`** — custom errors, retry com exponential backoff, schemas de erro

Se você ainda não leu essas skills, leia-as antes de gerar qualquer código com base nesta.

---

## Contexto do projeto

Todos os endpoints deste projeto são Azure Functions v4 rodando em TypeScript com `strict: true`. O projeto não usa a API v3 do Azure Functions. Cada endpoint:

- Recebe requests JSON via HTTP POST (salvo endpoints de saúde, que usam GET)
- Valida input com Zod antes de qualquer processamento
- Loga com `pino` via `src/shared/logger.ts` — nunca com `console.*`
- Gera um `requestId` (UUID) no início e o propaga em todos os logs e respostas
- Retorna respostas JSON com `Content-Type: application/json` explícito
- Segue o schema de erro definido: `{ error: { code, message, requestId } }`

Para endpoints que chamam o LLM (Azure OpenAI), aplicam-se também as regras de **gerenciamento de contexto da ADR-0002** — leia `AGENTS.md § Regras de gerenciamento de contexto` antes de implementar chamadas ao completion service.

---

## Regras prescritivas

### 1. API version
- **USE** a API v4 do Azure Functions: imports de `@azure/functions` incluem `app`, `HttpRequest`, `HttpResponseInit`, `InvocationContext`.
- **NUNCA USE** a API v3: `AzureFunction`, `Context`, `context.res = ...`, `context.req`.

### 2. Registro do handler
- **SEMPRE** registre o handler com `app.http('nome', { methods, authLevel, handler })` no mesmo arquivo do handler.
- O nome da função passado a `app.http` DEVE corresponder ao nome do arquivo pai (ex: pasta `query` → `app.http('query', ...)`).

### 3. requestId
- **SEMPRE** gere um UUID no início do handler: `const requestId = randomUUID();`
- **SEMPRE** passe `requestId` para o child logger, para todos os objetos de log de erro, e para TODAS as respostas retornadas (tanto sucesso quanto erro).
- Import: `import { randomUUID } from 'crypto';`

### 4. Logger
- **SEMPRE** crie um child logger no início do handler: `const log = logger.child({ requestId, fn: 'nomeDoHandler' });`
- Import: `import { logger } from '@shared/logger';`
- **NUNCA** use `console.log`, `console.error`, `console.warn`, `console.debug` — em nenhuma circunstância.
- Log de request recebido: `log.info({ method: request.method }, 'request received');`
- Log de request concluído: `log.info({ statusCode: 200, durationMs: Date.now() - start }, 'request completed');`
- Log de erro: `log.error({ err, requestId }, 'descrição do erro');`

### 5. Validação de input
- **SEMPRE** importe o schema Zod de `./validator.ts` — nunca defina schemas inline no handler.
- **SEMPRE** use `request.json()` para parsear o body: `const raw = await request.json();`
- **SEMPRE** use `.safeParse(raw)` (nunca `.parse()` que lança exceção):
  ```typescript
  const parsed = MeuSchema.safeParse(raw);
  if (!parsed.success) { /* retornar 400 */ }
  ```
- Após `safeParse`, use apenas `parsed.data` — nunca `raw` — para acessar os dados.

### 6. Retorno de resposta
- **SEMPRE** retorne `HttpResponseInit` com os três campos: `status`, `headers`, `body`.
- **SEMPRE** inclua `headers: { 'Content-Type': 'application/json' }`.
- **SEMPRE** inclua `requestId` no body de sucesso e de erro.
- Body DEVE ser `JSON.stringify(objeto)` — nunca objeto direto.

### 7. Schema de erro
- **SEMPRE** use este schema para respostas de erro:
  ```typescript
  { error: { code: string; message: string; requestId: string } }
  ```
- Codes por status HTTP:
  - 400 → `"VALIDATION_ERROR"`
  - 404 → `"NOT_FOUND"`
  - 502 → `"UPSTREAM_ERROR"`
  - 500 → `"INTERNAL_ERROR"`
- **NUNCA** inclua `stack`, `cause`, ou detalhes internos na resposta — logue internamente.

### 8. Exports
- O handler **DEVE** ser uma named export: `export async function nomeHandler(...)`
- **NUNCA** use `export default`.
- O registro `app.http(...)` fica no mesmo arquivo, fora da função.

### 9. Medir duração
- **SEMPRE** capture `const start = Date.now();` antes do processamento.
- **SEMPRE** calcule `durationMs: Date.now() - start` no log de conclusão.

---

## Template de endpoint

Copie e adapte este template para cada novo endpoint. Substitua os valores em `< >`.

```typescript
// src/functions/<modulo>/handler.ts
import { app, HttpRequest, HttpResponseInit, InvocationContext } from '@azure/functions';
import { randomUUID } from 'crypto';
import { logger } from '@shared/logger';
import { <NomeSchema> } from './validator';
import { <ServiceFunction> } from '@services/<service>';
import { <CustomError> } from '@shared/errors';

export async function <nomeHandler>(
  request: HttpRequest,
  context: InvocationContext,
): Promise<HttpResponseInit> {
  const requestId = randomUUID();
  const log = logger.child({ requestId, fn: '<nomeHandler>' });
  const start = Date.now();

  log.info({ method: request.method, path: '/<rota>' }, 'request received');

  // 1. Parse e validação de input
  const raw = await request.json();
  const parsed = <NomeSchema>.safeParse(raw);

  if (!parsed.success) {
    log.warn({ requestId, issues: parsed.error.issues }, 'validation failed');
    return {
      status: 400,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        error: { code: 'VALIDATION_ERROR', message: parsed.error.message, requestId },
      }),
    };
  }

  // 2. Lógica de negócio
  try {
    const result = await <ServiceFunction>(parsed.data);

    log.info({ statusCode: 200, durationMs: Date.now() - start }, 'request completed');

    return {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...result, requestId }),
    };
  } catch (err) {
    if (err instanceof <CustomError>) {
      log.warn({ err, requestId }, '<custom error context>');
      return {
        status: 502,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          error: { code: 'UPSTREAM_ERROR', message: '<mensagem segura>', requestId },
        }),
      };
    }

    log.error({ err, requestId }, 'unexpected error');
    return {
      status: 500,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        error: { code: 'INTERNAL_ERROR', message: 'Internal error', requestId },
      }),
    };
  }
}

app.http('<modulo>', {
  methods: ['POST'],
  authLevel: 'function',
  handler: <nomeHandler>,
});
```

---

## Exemplos de código completos

### ✅ DO — Query endpoint correto

```typescript
// src/functions/query/handler.ts
import { app, HttpRequest, HttpResponseInit, InvocationContext } from '@azure/functions';
import { randomUUID } from 'crypto';
import { logger } from '@shared/logger';
import { QueryRequestSchema } from './validator';
import { searchChunks } from '@services/search';
import { buildCompletion } from '@services/completion';
import { SearchError, CompletionError } from '@shared/errors';

export async function queryHandler(
  request: HttpRequest,
  context: InvocationContext,
): Promise<HttpResponseInit> {
  const requestId = randomUUID();
  const log = logger.child({ requestId, fn: 'queryHandler' });
  const start = Date.now();

  log.info({ method: request.method, path: '/api/query' }, 'request received');

  const raw = await request.json();
  const parsed = QueryRequestSchema.safeParse(raw);

  if (!parsed.success) {
    log.warn({ requestId, issues: parsed.error.issues }, 'validation failed');
    return {
      status: 400,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        error: { code: 'VALIDATION_ERROR', message: parsed.error.message, requestId },
      }),
    };
  }

  try {
    const chunks = await searchChunks(parsed.data.question);
    const { answer, sourceDocument } = await buildCompletion(parsed.data.question, chunks);

    log.info({ statusCode: 200, durationMs: Date.now() - start }, 'request completed');

    return {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ answer, source_document: sourceDocument, requestId }),
    };
  } catch (err) {
    if (err instanceof SearchError || err instanceof CompletionError) {
      log.warn({ err, requestId }, 'upstream service error');
      return {
        status: 502,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          error: { code: 'UPSTREAM_ERROR', message: 'Upstream service unavailable', requestId },
        }),
      };
    }

    log.error({ err, requestId }, 'unexpected handler error');
    return {
      status: 500,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        error: { code: 'INTERNAL_ERROR', message: 'Internal error', requestId },
      }),
    };
  }
}

app.http('query', {
  methods: ['POST'],
  authLevel: 'function',
  handler: queryHandler,
});
```

```typescript
// src/functions/query/validator.ts
import { z } from 'zod';

export const QueryRequestSchema = z.object({
  question: z.string().min(1).max(1000),
  sessionId: z.string().uuid().optional(),
  clientTier: z.enum(['Gold', 'Silver', 'Standard']).optional(),
});

export type QueryRequest = z.infer<typeof QueryRequestSchema>;
```

---

### ❌ DON'T — Anti-padrão 1: API v3 com console.log

```typescript
// ❌ ERRADO — API v3, console.log, sem requestId, sem Zod
import { AzureFunction, Context, HttpRequest } from '@azure/functions';

const httpTrigger: AzureFunction = async function (
  context: Context,
  req: HttpRequest,
): Promise<void> {
  const question = req.body?.question;          // ❌ sem Zod

  if (!question) {
    context.res = { status: 400, body: 'Missing question' };  // ❌ context.res (v3)
    return;
  }

  console.log(`Processing: ${question}`);       // ❌ console.log proibido

  const result = await callService(question);

  context.res = {                                // ❌ context.res (v3)
    status: 200,
    body: JSON.stringify({ answer: result }),    // ❌ sem requestId na resposta
  };
};

export default httpTrigger;                      // ❌ default export
```

---

### ❌ DON'T — Anti-padrão 2: Schema de erro e exposição de stack trace

```typescript
// ❌ ERRADO — stack trace exposto, schema de erro incorreto, sem Content-Type
try {
  const result = await callService(data);
  return { status: 200, body: JSON.stringify(result) };  // ❌ sem Content-Type, sem requestId
} catch (error) {
  console.error(error);                                   // ❌ console.error
  return {
    status: 500,
    body: JSON.stringify({
      message: error.message,   // ❌ schema errado (não usa { error: { code, message, requestId } })
      stack: error.stack,       // ❌ NUNCA expor stack trace em resposta de API
    }),
  };
}
```

---

### ❌ DON'T — Anti-padrão 3: Prompt hardcoded e sem context budget

```typescript
// ❌ ERRADO — prompt hardcoded, sem controle de tokens, sem requestId nos logs
const completion = await openai.chat.completions.create({
  model: 'gpt-4o',
  messages: [
    { role: 'system', content: 'Você é um assistente de logística.' }, // ❌ hardcoded
    { role: 'user', content: question },
    ...conversationHistory,  // ❌ sem limite de tokens — pode exceder o context budget
  ],
});
```

---

## Anti-padrões específicos gerados por IA

Estes são padrões que o Copilot gera sem guidance explícito. Todos violam as regras do projeto.

| Anti-padrão | O que o Copilot gera | O que usar |
|-------------|---------------------|------------|
| **API v3** | `import { AzureFunction, Context }` + `context.res = ...` | `import { app, HttpRequest, HttpResponseInit, InvocationContext }` + `return { status, headers, body }` |
| **console.log** | `console.log('Processing...')` | `log.info({ ... }, 'processing...')` |
| **Sem requestId** | Nenhuma geração de UUID | `const requestId = randomUUID()` no início |
| **Default export** | `export default httpTrigger` | `export async function queryHandler(...)` |
| **Validação manual** | `if (!req.body?.question)` | `MeuSchema.safeParse(raw)` |
| **Body sem Content-Type** | `{ status: 200, body: JSON.stringify(...) }` | `{ status: 200, headers: { 'Content-Type': 'application/json' }, body: ... }` |
| **Stack trace exposto** | `body: JSON.stringify({ message: err.message, stack: err.stack })` | `body: JSON.stringify({ error: { code: '...', message: '...', requestId } })` |
| **Prompt hardcoded** | `content: 'Você é um assistente...'` inline | `readFileSync('/prompts/system-prompt.md')` via `prompt-builder.ts` |
| **Histórico ilimitado** | Passa `conversationHistory` inteiro | Aplica janela deslizante de 4.000 tokens (ADR-0002) |
| **top-N fixo sem reranker** | `top: 5` direto no search | `top: 10` → reranker → top-5 (ADR-0002) |

---

## Checklist antes de submeter o código

Execute este checklist em todo endpoint gerado (com ou sem IA):

- [ ] Importa de `@azure/functions` v4: `app`, `HttpRequest`, `HttpResponseInit`, `InvocationContext`
- [ ] Não importa `AzureFunction`, `Context` da v3
- [ ] Handler é named export (não default)
- [ ] `randomUUID()` gerado no início e atribuído a `requestId`
- [ ] Child logger criado: `logger.child({ requestId, fn: '...' })`
- [ ] Nenhum `console.*` no arquivo
- [ ] Input parseado com `await request.json()` + `Schema.safeParse(raw)`
- [ ] Resposta de erro 400 usa `parsed.error.message` e inclui `requestId`
- [ ] Todos os returns incluem `headers: { 'Content-Type': 'application/json' }`
- [ ] Todos os returns incluem `requestId` no body
- [ ] Nenhum `stack`, `cause` ou detalhe interno no body de resposta
- [ ] `app.http(...)` registrado no final do arquivo
- [ ] `durationMs` calculado e logado no request completed
- [ ] Se endpoint chama LLM: system prompt lido de `/prompts/system-prompt.md`, não hardcoded
- [ ] Se endpoint chama LLM: context budget respeitado (ADR-0002: ≤ 16.000 tokens total)

---

## Relação com outras skills

```
foundation/typescript-conventions.md  ←── leia primeiro
foundation/error-handling.md          ←── leia primeiro (define retry, custom errors)
         │
         ▼
domain/azure-functions-endpoint.md    ←── ESTA SKILL
         │
         ▼
artifact/create-rag-endpoint.md       ←── usa esta skill como base
artifact/create-integration-test.md   ←── testa endpoints criados com esta skill
```
