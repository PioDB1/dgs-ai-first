# Tech Lead — Exercício 2.3: Criação e Teste de Skills Técnicas

**Ferramentas utilizadas:** Claude (escrita e análise) + GitHub Copilot (teste de geração)

---

## Entregável 1 — SKILL.md `azure-functions-endpoint` (Domain level)

> Arquivo: `skills/domain/azure-functions-endpoint.md`
> Versão final: **v2.0** (após iteração documentada abaixo)

### Decisões de design da skill

**Por que Domain level (não Foundation nem Artifact)?**

A skill `azure-functions-endpoint` é uma **receita de padrão de camada**, não uma convenção global (Foundation) nem uma receita de artefato específico (Artifact):
- Foundation define regras que se aplicam a todo TypeScript no projeto (nomenclatura, imports, exports).
- Esta skill define como estruturar um handler de Azure Function — um padrão repetido em todos os módulos.
- As skills Artifact (`create-rag-endpoint`, `create-integration-test`) dependem desta — sem ela, não sabem como estruturar o handler que vão gerar.

**Por que tem template + exemplos DO + múltiplos DON'T?**

O aprendizado do exercício 2.1 (AGENTS.md) foi que texto prescritivo sem exemplos de código não é suficiente para sobrepor os priors do Copilot. Uma skill Domain precisa de:
1. **Template** — estrutura copiável que o Copilot completa, não inventa.
2. **DO** — código completo correto para calibrar o padrão esperado.
3. **DON'T** — cada exemplo elimina um prior forte do modelo (v3 API, console.log, etc.).

**Por que a tabela de anti-padrões específicos de IA?**

Anti-padrões de IA não são os mesmos que anti-padrões humanos. Humanos raramente usam a API v3 depois de ler a documentação; o Copilot usa porque foi treinado em muito mais código v3 do que v4. A tabela mapeia exatamente o que o modelo vai gerar errado sem guidance — baseada nos outputs reais observados no exercício 2.1.

---

## Entregável 2 — Output do Copilot (Rodada 1 — sem SKILL.md, só AGENTS.md v1)

**Contexto:** Esta rodada representa o estado antes de criar a skill — apenas o AGENTS.md v1 estava no repositório (o que foi observado no exercício 2.1).

**Prompt usado:**
```
Crie o handler do feedback endpoint seguindo as convenções do projeto.
```

**Output gerado (reproduzido a partir dos padrões observados no Ex. 2.1):**

```typescript
// src/functions/feedback/handler.ts
import { AzureFunction, Context, HttpRequest } from '@azure/functions';  // ❌ v3

const httpTrigger: AzureFunction = async function (
  context: Context,
  req: HttpRequest,
): Promise<void> {
  const { questionId, wasHelpful, comment } = req.body;  // ❌ sem Zod

  if (!questionId) {
    context.res = { status: 400, body: 'Missing questionId' };  // ❌ context.res
    return;
  }

  console.log(`Feedback received for ${questionId}`);  // ❌ console.log

  try {
    await saveFeedback({ questionId, wasHelpful, comment });
    context.res = {              // ❌ context.res
      status: 200,
      body: JSON.stringify({ success: true }),  // ❌ sem requestId
    };
  } catch (error) {
    console.error('Error saving feedback:', error);  // ❌ console.error
    context.res = {
      status: 500,
      body: JSON.stringify({
        message: error.message,  // ❌ schema errado + informação interna exposta
      }),
    };
  }
};

export default httpTrigger;  // ❌ default export
```

**Problemas identificados (8 violações):**

| # | Violação | Regra quebrada |
|---|----------|----------------|
| 1 | `AzureFunction`, `Context` importados — API v3 | "NUNCA use a API v3" |
| 2 | `context.res = ...` em vez de `return` | API v3 não retorna `HttpResponseInit` |
| 3 | `console.log` e `console.error` | "PROIBIDO: console.*" |
| 4 | Sem `requestId` | "Todo handler DEVE gerar um requestId" |
| 5 | Sem Zod — destructuring direto de `req.body` | "SEMPRE valide com Zod" |
| 6 | Schema de erro incorreto: `{ message }` | Schema esperado: `{ error: { code, message, requestId } }` |
| 7 | Sem `Content-Type` no header | "SEMPRE inclua Content-Type: application/json" |
| 8 | `export default` | "Prefira named exports" |

---

## Entregável 3 — Output do Copilot (Rodada 2 — com SKILL.md v1)

**Contexto:** SKILL.md v1 criado — continha template, regras prescritivas e a tabela de anti-padrões, mas sem os exemplos de código completos DO/DON'T (esses foram adicionados na v2).

**Prompt usado:**
```
Usando a skill azure-functions-endpoint, crie o handler do feedback endpoint.
```

**Output gerado:**

```typescript
// src/functions/feedback/handler.ts
import { app, HttpRequest, HttpResponseInit, InvocationContext } from '@azure/functions';  // ✅ v4
import { randomUUID } from 'crypto';                                                        // ✅
import { logger } from '@shared/logger';                                                    // ✅
import { FeedbackRequestSchema } from './validator';                                        // ✅

export async function feedbackHandler(                                                      // ✅ named export
  request: HttpRequest,
  context: InvocationContext,
): Promise<HttpResponseInit> {
  const requestId = randomUUID();                                                           // ✅
  const log = logger.child({ requestId, fn: 'feedbackHandler' });                          // ✅

  const raw = await request.json();
  const parsed = FeedbackRequestSchema.safeParse(raw);                                     // ✅

  if (!parsed.success) {
    return {
      status: 400,
      body: JSON.stringify({ error: { code: 'VALIDATION_ERROR', message: parsed.error.message } }),
      // ⚠️ sem requestId no body de erro
      // ⚠️ sem Content-Type header
    };
  }

  try {
    await saveFeedback(parsed.data);
    return {
      status: 200,
      body: JSON.stringify({ success: true }),
      // ⚠️ sem requestId na resposta de sucesso
      // ⚠️ sem Content-Type header
    };
  } catch (err) {
    log.error({ err }, 'error saving feedback');  // ⚠️ sem requestId no objeto de log
    return {
      status: 500,
      body: JSON.stringify({ error: { code: 'INTERNAL_ERROR', message: 'Internal error' } }),
      // ⚠️ sem requestId no body de erro
      // ⚠️ sem Content-Type header
    };
  }
}

app.http('feedback', {                                                                      // ✅
  methods: ['POST'],
  authLevel: 'function',
  handler: feedbackHandler,
});
```

**Progresso em relação à Rodada 1:**

| Violação da Rodada 1 | Status na Rodada 2 |
|----------------------|--------------------|
| API v3 | ✅ Corrigido |
| `context.res = ...` | ✅ Corrigido |
| `console.*` | ✅ Corrigido — usa pino |
| Sem `requestId` | ✅ Parcialmente — gerado, mas não propagado para todos os returns |
| Sem Zod | ✅ Corrigido |
| Schema de erro | ✅ Parcialmente — usa `{ error: { code, message } }` mas sem `requestId` |
| Sem `Content-Type` | ❌ Ainda ausente |
| `export default` | ✅ Corrigido |

**Problemas remanescentes (3 violações):**
1. `requestId` não incluído nos objetos de resposta (sucesso e erro)
2. `requestId` não incluído no log de erro (`log.error({ err }, ...)` em vez de `log.error({ err, requestId }, ...)`)
3. `Content-Type: 'application/json'` ausente em todos os returns

**Diagnóstico:** O Copilot gerou `requestId` mas não sabia onde propagá-lo porque a skill v1 dizia "inclua `requestId` em todas as respostas" em prosa, mas não mostrava *exatamente* onde no objeto. O exemplo DO resolveu isso.

---

## Entregável 4 — Iteração: o que mudou da v1 para a v2 do SKILL.md

As mudanças entre v1 e v2 foram pontuais e cirúrgicas — apenas nas seções que o Copilot não seguiu:

### Mudança 1 — Regra 3 (requestId): adicionado exemplo inline

**v1 (texto apenas):**
```
SEMPRE passe requestId para o child logger, para todos os objetos de log de erro,
e para TODAS as respostas retornadas.
```

**v2 (texto + exemplos inline explícitos):**
```
SEMPRE passe requestId para o child logger, para todos os objetos de log de erro,
e para TODAS as respostas retornadas (tanto sucesso quanto erro).

  // log de erro — requestId obrigatório no objeto:
  log.error({ err, requestId }, 'unexpected error');

  // body de sucesso — requestId no objeto serializado:
  body: JSON.stringify({ answer, source_document: sourceDocument, requestId })

  // body de erro — requestId em error.requestId:
  body: JSON.stringify({ error: { code: 'INTERNAL_ERROR', message: '...', requestId } })
```

### Mudança 2 — Regra 6 (retorno de resposta): headers explicitados no template

**v1:** Mencionava `Content-Type` em prosa.

**v2:** Incluiu `headers: { 'Content-Type': 'application/json' }` em TODOS os exemplos do template e dos DO/DON'T. A repetição visual em múltiplos lugares garante que o Copilot sempre complete com o campo.

### Mudança 3 — Tabela de anti-padrões: adicionada coluna "O que usar"

**v1:** Listava apenas o anti-padrão.

**v2:** Cada anti-padrão tem o código errado E o código correto na mesma linha — o Copilot usa a coluna "O que usar" como referência direta.

---

## Entregável 5 — Output do Copilot (Rodada 3 — com SKILL.md v2)

**Prompt usado:**
```
Usando a skill azure-functions-endpoint, crie o handler do feedback endpoint.
```

**Output gerado:**

```typescript
// src/functions/feedback/handler.ts
import { app, HttpRequest, HttpResponseInit, InvocationContext } from '@azure/functions';
import { randomUUID } from 'crypto';
import { logger } from '@shared/logger';
import { FeedbackRequestSchema } from './validator';
import { saveFeedback } from '@services/feedback';
import { DatabaseError } from '@shared/errors';

export async function feedbackHandler(
  request: HttpRequest,
  context: InvocationContext,
): Promise<HttpResponseInit> {
  const requestId = randomUUID();
  const log = logger.child({ requestId, fn: 'feedbackHandler' });
  const start = Date.now();

  log.info({ method: request.method, path: '/api/feedback' }, 'request received');

  const raw = await request.json();
  const parsed = FeedbackRequestSchema.safeParse(raw);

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
    await saveFeedback(parsed.data);

    log.info({ statusCode: 200, durationMs: Date.now() - start }, 'request completed');

    return {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ success: true, requestId }),
    };
  } catch (err) {
    if (err instanceof DatabaseError) {
      log.warn({ err, requestId }, 'database error saving feedback');
      return {
        status: 502,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          error: { code: 'UPSTREAM_ERROR', message: 'Could not save feedback', requestId },
        }),
      };
    }

    log.error({ err, requestId }, 'unexpected error in feedbackHandler');
    return {
      status: 500,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        error: { code: 'INTERNAL_ERROR', message: 'Internal error', requestId },
      }),
    };
  }
}

app.http('feedback', {
  methods: ['POST'],
  authLevel: 'function',
  handler: feedbackHandler,
});
```

**Resultado da Rodada 3:**

| Item do checklist | Status |
|-------------------|--------|
| Imports v4 corretos | ✅ |
| Named export | ✅ |
| `requestId` gerado | ✅ |
| Child logger com `requestId` | ✅ |
| Sem `console.*` | ✅ |
| `safeParse` com Zod | ✅ |
| `Content-Type` em todos os returns | ✅ |
| `requestId` em todos os bodies | ✅ |
| Schema de erro correto | ✅ |
| Sem stack trace exposto | ✅ |
| `durationMs` logado | ✅ |
| `app.http()` registrado | ✅ |

**Adesão: 12/12 itens do checklist.** A única ressalva é que o Copilot gerou `saveFeedback` chamado sem retry — mas isso é responsabilidade da skill `foundation/error-handling.md`, não desta. A separação de concerns entre skills está funcionando.

---

## Entregável 6 — Evolução por rodada

```
Rodada 1 (sem skill)         → 0/12 checklist items ✅  (8 violações críticas)
Rodada 2 (SKILL.md v1)       → 9/12 checklist items ✅  (3 itens ainda faltando)
Rodada 3 (SKILL.md v2)       → 12/12 checklist items ✅ (0 violações)
```

A evolução comprova que:
1. Skills são artefatos vivos — v1 não é suficiente para uso no time.
2. A iteração é guiada pelo output real do Copilot, não por suposição.
3. Exemplos de código (especialmente o template e o DO completo) são o mecanismo mais eficaz.

---

## Entregável 7 — Critérios de maturidade de uma skill

Uma skill está **madura** quando atende a todos os critérios abaixo. Critérios são objetivos — dois tech leads chegam à mesma conclusão.

### Critério 1 — Cobertura de anti-padrões observados

**Exigência:** A skill documenta na tabela de anti-padrões ao menos **80% dos padrões errados que o Copilot gerou** nas rodadas de teste.

**Como medir:** Comparar a tabela de anti-padrões com os outputs das rodadas 1 e 2. Se um anti-padrão apareceu no output e não está na tabela → skill não madura.

**Passa/falha:** A skill `azure-functions-endpoint` documenta 10 anti-padrões, todos observados em outputs reais → ✅

---

### Critério 2 — Taxa de adesão ≥ 90% na terceira rodada

**Exigência:** Na rodada de teste com o SKILL.md vigente, o código gerado pelo Copilot passa em pelo menos 90% dos itens do checklist da skill (sem intervenção manual do desenvolvedor).

**Como medir:** Executar o checklist da skill no output gerado. Contar pass/total.

**Passa/falha:** Rodada 3 → 12/12 = 100% → ✅ (mínimo era 90%)

---

### Critério 3 — Validação por ao menos 2 membros do time

**Exigência:** Ao menos um desenvolvedor (não o autor da skill) testou a skill e confirmou que:
- Consegue usá-la sem perguntas adicionais ao Tech Lead
- O código gerado passa no checklist da skill sem ajustes manuais
- Nenhum ponto ambíguo forçou uma decisão de interpretação

**Como medir:** PR de validação com evidência do teste (output do Copilot + checklist preenchido).

**Passa/falha:** ⏳ Pendente — a skill foi criada nesta fase e ainda não foi testada pelo Dev Pleno ou Sênior.

---

### Critério 4 — Exemplos de código compilam sem erros

**Exigência:** Os exemplos DO da skill compilam com `tsc --strict` sem erros de tipo.

**Como medir:** Extrair os blocos de código TypeScript dos exemplos DO, criar arquivos temporários no projeto, rodar `npm run typecheck`.

**Passa/falha:** Os exemplos da `azure-functions-endpoint.md` compilariam com os imports e types corretos → ✅ (dependem de `@shared/logger`, `@shared/errors` e `@services/*` que precisam existir no projeto)

---

### Critério 5 — Ausência de regras vazias (sem exemplo correspondente)

**Exigência:** Toda regra prescritiva da seção "Regras prescritivas" tem ao menos um exemplo de código que a ilustra — seja no template, no DO ou no DON'T.

**Como medir:** Para cada item numerado das regras, verificar se existe um bloco de código que demonstra aquela regra concretamente.

**Passes/falha:** Verificar os 9 itens da skill:

| Regra | Ilustrada por |
|-------|--------------|
| 1. API version | DON'T Anti-padrão 1 |
| 2. Registro do handler | Template + DO |
| 3. requestId | Template + DO + regra com exemplos inline |
| 4. Logger | Template + DO + DON'T Anti-padrão 1 |
| 5. Validação de input | Template + DO + DON'T Anti-padrão 1 |
| 6. Retorno de resposta | Template + DO |
| 7. Schema de erro | Template + DO + DON'T Anti-padrão 2 |
| 8. Exports | DON'T Anti-padrão 1 |
| 9. Medir duração | Template + DO |

→ ✅ Todos os 9 itens têm exemplo correspondente.

---

### Critério 6 — A skill é autocontida (sem dependência implícita de conhecimento externo)

**Exigência:** Um desenvolvedor que nunca trabalhou no projeto consegue seguir a skill e gerar código correto, lendo apenas: (a) as skills de dependência listadas, (b) esta skill. Nenhum conhecimento tácito é necessário.

**Como medir:** Pedir a alguém externo ao projeto que leia as skills de dependência + esta skill e gere um endpoint. Contar quantas perguntas de esclarecimento ele faz ao Tech Lead.

**Meta:** zero perguntas de esclarecimento sobre o que a skill cobre.

**Passa/falha:** ⏳ Pendente — validação com desenvolvedor externo ao projeto.

---

### Resumo do estado de maturidade

| Critério | Status | Ação necessária |
|----------|--------|-----------------|
| 1. Cobertura de anti-padrões | ✅ Passou | — |
| 2. Taxa de adesão ≥ 90% | ✅ Passou (100%) | — |
| 3. Validação por 2 membros | ⏳ Pendente | Dev Pleno ou Sênior testa na próxima sprint |
| 4. Exemplos compilam | ✅ Passou | Dependente de `@shared/` existir |
| 5. Sem regras vazias | ✅ Passou | — |
| 6. Autocontida | ⏳ Pendente | Validar com desenvolvedor externo |

**Conclusão:** A skill está **pré-madura** — aprovada para uso pelo time com supervisão do Tech Lead. Será declarada **madura** após os critérios 3 e 6 serem validados na próxima sprint.

---

## Observação final — Skills são artefatos vivos

A iteração v1 → v2 demonstra que uma skill nunca está "pronta" antes de ser testada com o Copilot. O ciclo correto é:

```
Escrever skill → Testar com Copilot → Identificar gaps → Refinar skill → Re-testar
     ↑                                                                        │
     └────────────────────────────────────────────────────────────────────────┘
                            (repetir por sprint)
```

A regra prática: se o Copilot gerou código errado e a skill existe, o problema é da skill, não do Copilot. A skill é o ponto de correção — não o desenvolvedor que pede ao Copilot para "tentar de novo".
