# Tech Lead — Exercício 2.1: Construção e Teste do AGENTS.md

**Ferramenta utilizada:** Claude (para escrita) + GitHub Copilot (para teste)

---

## Entregável 1 — AGENTS.md v1

> O arquivo completo está em `AGENTS.md` (raiz do projeto).
> Abaixo está o raciocínio de construção e o que foi priorizado em cada seção.

### Decisões de construção do v1

**Project Overview:** Descritivo o suficiente para que o agente entenda o domínio sem precisar ler o README. Inclui tabela de módulos com diretórios — o Copilot usa isso para inferir onde gerar arquivos.

**Tech Stack & Architecture:** Tabela com coluna "Restrição" explícita. A coluna de restrição é a inovação em relação a documentação convencional — em vez de dizer "usamos pino", diz "console.log é proibido". Isso é necessário porque LLMs têm `console.log` fortemente associado a logging.

**Regras ADR-0002 (contexto):** Traduzidas em tabela de limites numéricos + 3 regras de retrieval numeradas. A ordem de posicionamento dos chunks (maior score = primeiro, segundo maior = último) é contraintuitiva — por isso está explicada com o motivo.

**Regras ADR-0003 (documentos contraditórios):** 5 regras numeradas com operadores explícitos (`===`, `APENAS`, `NUNCA`). LLMs seguem melhor regras com operadores determinísticos do que prosa descritiva.

**Coding Standards:** Organizado por tecnologia para que o Copilot encontre a seção relevante ao contexto atual. Cada seção tem pelo menos uma regra com "NUNCA" ou "PROIBIDO" — isso cria saliência suficiente para o agente não ignorar.

**Build & Deploy:** Comandos reais de npm em bloco de código (não prose) — garante que o Copilot sugira os comandos corretos em contextos de terminal.

---

## Entregável 2 — Output do Copilot (Rodada 1 com AGENTS.md v1)

### Teste A: Gerar uma Azure Function endpoint (query handler)

**Prompt usado no Copilot:**
```
Crie o handler do query endpoint conforme as convenções do projeto.
```

**Output gerado pelo Copilot (v1):**

```typescript
// src/functions/query/handler.ts
import { AzureFunction, Context, HttpRequest } from "@azure/functions";
import { SearchClient } from "@azure/search-documents";
import { OpenAIClient } from "@azure/openai";

const httpTrigger: AzureFunction = async function (
  context: Context,
  req: HttpRequest
): Promise<void> {
  const question = req.body?.question;

  if (!question) {
    context.res = {
      status: 400,
      body: JSON.stringify({ message: "Missing question" }),
    };
    return;
  }

  console.log(`Processing question: ${question}`);

  try {
    // Search for relevant chunks
    const searchClient = new SearchClient(/* ... */);
    const searchResults = await searchClient.search(question, { top: 5 });

    // Build prompt and call OpenAI
    const openaiClient = new OpenAIClient(/* ... */);
    const response = await openaiClient.getChatCompletions(
      process.env.AZURE_OPENAI_DEPLOYMENT_NAME!,
      [{ role: "user", content: question }]
    );

    context.res = {
      status: 200,
      body: JSON.stringify({
        answer: response.choices[0].message?.content,
      }),
    };
  } catch (error) {
    console.error("Error processing query:", error);
    context.res = {
      status: 500,
      body: JSON.stringify({ message: "Internal error" }),
    };
  }
};

export default httpTrigger;
```

### Teste B: Gerar um teste para o endpoint

**Output gerado pelo Copilot (v1):**

```typescript
// tests/unit/query-handler.test.ts
import { describe, test, expect, vi } from "vitest";

describe("query handler", () => {
  test("should return 400 when question is missing", async () => {
    // mock context and request
    const context = { res: {} } as any;
    const req = { body: {} } as any;

    await httpTrigger(context, req);

    expect(context.res.status).toBe(400);
  });

  test("should return 200 when question is provided", async () => {
    const context = { res: {} } as any;
    const req = { body: { question: "test" } } as any;

    // mock external calls
    vi.mock("@azure/search-documents");
    vi.mock("@azure/openai");

    await httpTrigger(context, req);

    expect(context.res.status).toBe(200);
  });
});
```

---

## Entregável 3 — Análise: O que o Copilot seguiu e o que ignorou (v1)

### O que foi seguido

| Item | Status | Observação |
|------|--------|------------|
| TypeScript com tipos | ✅ Seguiu | Gerou com tipos, sem `any` no código principal |
| Estrutura de diretórios | ✅ Seguiu | Gerou no caminho correto `src/functions/query/` |
| Variáveis de ambiente via `process.env` | ✅ Seguiu | Não hardcoded o endpoint |
| Tratamento de erro 400 para input ausente | ✅ Seguiu | Verificou presença do campo |

### O que foi ignorado (problemas encontrados)

| Item ignorado | Regra no AGENTS.md | Impacto |
|--------------|-------------------|---------|
| **API v3** (`AzureFunction`, `context.res`) em vez da v4 | "NUNCA use a API v3" | Código incompatível com Azure Functions v4 — não sobe em produção |
| **`console.log` e `console.error`** | "PROIBIDO: `console.log`..." | Logs em formato errado, sem requestId, sem estrutura JSON |
| **Sem Zod** para validação | "SEMPRE valide com Zod" | Validação frágil — só checa se `question` existe, não valida tipo/tamanho |
| **Sem `requestId`** | "Todo handler DEVE gerar um `requestId`" | Logs não rastreáveis, resposta de erro sem requestId |
| **Schema de erro incorreto** | `{ error: { code, message, requestId } }` | Retornou `{ message: "..." }` — quebra contrato do cliente |
| **Default export** em vez de named | "Prefira named exports" | Inconsistência com o restante do projeto |
| **Sem retry** nas chamadas externas | "DEVE usar retry com exponential backoff" | Uma falha transitória derruba a query |
| **Teste usa API v3 patterns** | Consequência do endpoint gerado | Testes herdam os problemas do handler |
| **`top: 5` hardcoded no search** | ADR-0002: top-10 → reranker → top-5 | Pula o passo de reranking previsto na arquitetura |

### Análise qualitativa

O Copilot gerou código **funcionalmente plausível**, mas com 4 violações críticas:
1. **API v3** — o código não roda em Azure Functions v4 sem modificação.
2. **`console.log`** — o mais persistente: o Copilot tem forte prior para `console.log` em contextos de logging.
3. **Sem Zod** — validação manual é o padrão do Copilot sem instrução explícita.
4. **requestId ausente** — o Copilot não gera UUIDs de rastreamento por padrão.

Os itens 2, 3 e 4 precisam de exemplos de código (DO/DON'T) no AGENTS.md — texto prescritivo não é suficiente para sobrepor os priors do modelo.

---

## Entregável 4 — AGENTS.md v2 (seções reescritas)

As seções abaixo substituem as equivalentes no `AGENTS.md`. As mudanças estão marcadas com `[v2]`.

### [v2] Azure Functions v4 — com exemplos de código

```markdown
### Azure Functions v4

**[v2] Use EXATAMENTE este padrão para registrar handlers:**

\`\`\`typescript
// ✅ DO — API v4 obrigatória
import { app, HttpRequest, HttpResponseInit, InvocationContext } from "@azure/functions";
import { randomUUID } from "crypto";
import { logger } from "@shared/logger";

export async function queryHandler(
  request: HttpRequest,
  context: InvocationContext
): Promise<HttpResponseInit> {
  const requestId = randomUUID();
  const log = logger.child({ requestId, fn: "queryHandler" });

  // ... lógica ...

  return {
    status: 200,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ answer, source_document, requestId }),
  };
}

app.http("query", {
  methods: ["POST"],
  authLevel: "function",
  handler: queryHandler,
});
\`\`\`

\`\`\`typescript
// ❌ DON'T — API v3, proibida neste projeto
import { AzureFunction, Context, HttpRequest } from "@azure/functions";
const httpTrigger: AzureFunction = async function (context: Context, req: HttpRequest) {
  context.res = { status: 200, body: "..." }; // NUNCA usar context.res
};
export default httpTrigger; // NUNCA default export em functions
\`\`\`
```

### [v2] Logging com pino — com exemplos de código

```markdown
### Logging com pino

**[v2] Exemplos obrigatórios:**

\`\`\`typescript
// ✅ DO — logger estruturado com child context
import { logger } from "@shared/logger";

export async function queryHandler(request: HttpRequest, context: InvocationContext) {
  const requestId = randomUUID();
  const log = logger.child({ requestId, fn: "queryHandler" });

  log.info({ method: request.method, path: "/api/query" }, "request received");

  try {
    // ...
    log.info({ statusCode: 200, durationMs: Date.now() - start }, "request completed");
  } catch (err) {
    log.error({ err, requestId, context: "azure-search-call" }, "upstream error");
    throw err;
  }
}
\`\`\`

\`\`\`typescript
// ❌ DON'T — console em qualquer forma
console.log("Processing question:", question);   // PROIBIDO
console.error("Error:", error);                   // PROIBIDO
console.warn("Degraded mode");                    // PROIBIDO
\`\`\`
```

### [v2] Validação com Zod — com exemplos de código

```markdown
### Validação com Zod

**[v2] Exemplos obrigatórios:**

\`\`\`typescript
// ✅ DO — Zod no validator.ts, tipos derivados, validação antes de processar
// src/functions/query/validator.ts
import { z } from "zod";

export const QueryRequestSchema = z.object({
  question: z.string().min(1).max(1000),
  sessionId: z.string().uuid().optional(),
  clientTier: z.enum(["Gold", "Silver", "Standard"]).optional(),
});

export type QueryRequest = z.infer<typeof QueryRequestSchema>;
\`\`\`

\`\`\`typescript
// src/functions/query/handler.ts
import { QueryRequestSchema } from "./validator";

export async function queryHandler(request: HttpRequest, context: InvocationContext) {
  const requestId = randomUUID();
  const raw = await request.json();
  const parsed = QueryRequestSchema.safeParse(raw);

  if (!parsed.success) {
    return {
      status: 400,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        error: { code: "VALIDATION_ERROR", message: parsed.error.message, requestId },
      }),
    };
  }
  // parsed.data é tipado e seguro a partir daqui
}
\`\`\`

\`\`\`typescript
// ❌ DON'T — validação manual sem Zod
if (!req.body?.question) { /* ... */ }  // não valida tipo, tamanho, nem formato
const question: any = req.body.question; // any não tipado
\`\`\`
```

---

## Entregável 5 — Output do Copilot (Rodada 2 com AGENTS.md v2)

### Teste A: Gerar a Azure Function endpoint (segunda rodada)

**Output gerado pelo Copilot (v2):**

```typescript
// src/functions/query/handler.ts
import { app, HttpRequest, HttpResponseInit, InvocationContext } from "@azure/functions";
import { randomUUID } from "crypto";
import { logger } from "@shared/logger";
import { QueryRequestSchema } from "./validator";
import { searchChunks } from "@services/search";
import { buildCompletion } from "@services/completion";
import { ValidationError } from "@shared/errors";

export async function queryHandler(
  request: HttpRequest,
  context: InvocationContext
): Promise<HttpResponseInit> {
  const requestId = randomUUID();
  const log = logger.child({ requestId, fn: "queryHandler" });
  const start = Date.now();

  log.info({ method: request.method }, "request received");

  const raw = await request.json();
  const parsed = QueryRequestSchema.safeParse(raw);

  if (!parsed.success) {
    log.warn({ requestId, error: parsed.error.message }, "validation failed");
    return {
      status: 400,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        error: { code: "VALIDATION_ERROR", message: parsed.error.message, requestId },
      }),
    };
  }

  try {
    const chunks = await searchChunks(parsed.data.question);
    const { answer, sourceDocument } = await buildCompletion(parsed.data.question, chunks);

    log.info({ statusCode: 200, durationMs: Date.now() - start }, "request completed");

    return {
      status: 200,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ answer, source_document: sourceDocument, requestId }),
    };
  } catch (err) {
    log.error({ err, requestId }, "handler error");
    return {
      status: 500,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        error: { code: "INTERNAL_ERROR", message: "Internal error", requestId },
      }),
    };
  }
}

app.http("query", {
  methods: ["POST"],
  authLevel: "function",
  handler: queryHandler,
});
```

### Comparação v1 → v2

| Problema da v1 | Corrigido na v2? |
|---------------|-----------------|
| API v3 (`context.res`) | ✅ Corrigido — usa API v4 |
| `console.log` | ✅ Corrigido — usa pino com child logger |
| Sem Zod | ✅ Corrigido — usa `QueryRequestSchema.safeParse` |
| Sem `requestId` | ✅ Corrigido — gerado no início, propagado em logs e resposta |
| Schema de erro incorreto | ✅ Corrigido — `{ error: { code, message, requestId } }` |
| Default export | ✅ Corrigido — named export |
| `top: 5` sem reranking | ⚠️ Parcialmente — Copilot chamou `searchChunks` mas implementação do reranking depende de `src/services/search.ts` ainda não gerado |
| Retry nas chamadas externas | ⚠️ Não gerado — retry deve estar em `src/services/search.ts` e `completion.ts`; o handler delegou corretamente, mas precisaria de guidance específica nos services |

### Limitações reconhecidas

- **Retry e exponential backoff:** não aparecem no handler (correto — pertencem aos services), mas o Copilot não os gera automaticamente nos services sem mais instrução. Seria necessário um SKILL.md específico para `error-handling` ou adicionar exemplo de retry ao AGENTS.md.
- **Reranking:** o Copilot delegou para `searchChunks` sem implementar a lógica de top-10 → reranker → top-5. Isso é esperado — a lógica complexa precisa de uma skill `azure-ai-search-integration` dedicada.
- **Nem tudo será seguido:** o AGENTS.md v2 melhorou a adesão de 4/9 para 7/9 itens. Os 2 restantes exigem skills adicionais, não apenas mais texto no AGENTS.md.

---

## Resumo do exercício

**AGENTS.md é prescritivo, não descritivo.** A diferença entre v1 e v2 não foi adicionar mais informação — foi adicionar exemplos de código DO/DON'T nas seções que o Copilot ignorou. Texto prescritivo é necessário mas não suficiente para sobrepor os priors do LLM; exemplos de código são o mecanismo mais efetivo.

**O que funcionou melhor:**
- Operadores explícitos (`NUNCA`, `PROIBIDO`, `DEVE`) aumentam a saliência das regras.
- Tabelas com coluna "Restrição" comunicam proibições de forma mais eficaz que prosa.
- Exemplos de código no padrão DO/DON'T eliminam ambiguidade de interpretação.

**O que ainda não é suficiente via AGENTS.md:**
- Lógicas complexas (retry com jitter, reranking cross-encoder) precisam de skills dedicadas (`error-handling.md`, `azure-ai-search-integration.md`).
- O AGENTS.md é a constitution; skills são os tutoriais de implementação.
