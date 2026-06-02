# ADR-0002: Estratégia de Gerenciamento de Contexto

## Status: Proposto

---

## Contexto

O assistente da NovaTech opera sobre uma base de ~12M tokens de documentação. A cada query, o LLM não recebe a base inteira — recebe um contexto montado dinamicamente com partes estáticas e dinâmicas. A qualidade da resposta depende diretamente de como esse contexto é composto.

**Forças que atuam nesta decisão:**

- **Orçamento de contexto limitado:** O GPT-4o tem janela de 128K tokens, mas usar toda a janela não é desejável — contextos muito grandes aumentam latência, custo e o risco de *context rot* (informação relevante "esquecida" pelo modelo quando há muito ruído ao redor).
- **Perguntas multi-domínio:** Atendentes frequentemente cruzam domínios em uma única pergunta. Ex: *"Cliente Gold pediu devolução de carga de 600kg para o Norte — qual o prazo e quanto custa o frete de retorno?"* Essa pergunta ativa SLA-2024, POL-001 e PROC-042-v2 simultaneamente.
- **Conversas longas no Teams:** O assistente será integrado ao Teams, onde o atendente pode fazer múltiplas perguntas na mesma sessão. O histórico da conversa cresce a cada turno e compete com os chunks por espaço no contexto.
- **Efeito *lost in the middle*:** Estudos mostram que LLMs processam melhor informação no início e no fim do contexto. Chunks posicionados no meio de um contexto longo têm menor probabilidade de influenciar a resposta — o que pode fazer o modelo ignorar o chunk mais relevante se ele estiver mal posicionado.
- **Documentos contraditórios:** A base tem versões conflitantes do mesmo documento (PROC-042 vs PROC-042-v2). Se ambas forem recuperadas para a mesma query, o modelo pode misturar as versões sem que o atendente perceba.

**Questões que esta ADR precisa responder:**

1. Qual o tamanho máximo de contexto por query?
2. Quantos chunks são recuperados e como são posicionados no prompt?
3. Como tratar perguntas que cruzam múltiplos domínios?
4. Como gerenciar o histórico de conversa sem deixar o contexto crescer indefinidamente?

---

## Decisão

Adotaremos uma estratégia de **contexto orçamentado com janela deslizante de histórico**, com as seguintes definições:

### 1. Orçamento de contexto por query

O contexto total por query será limitado a **16K tokens**, distribuídos assim:

| Parte | Tipo | Orçamento |
|---|---|---|
| System prompt | Estático | ~2.000 tokens |
| Metadados do cliente (tier, histórico do chamado) | Dinâmico | ~300 tokens |
| Chunks recuperados | Dinâmico | ~8.000 tokens (até 16 chunks de 500 tokens) |
| Histórico de conversa (janela deslizante) | Dinâmico | ~4.000 tokens |
| Pergunta atual | Dinâmico | ~200 tokens |
| **Total** | | **~14.500 tokens** (~11% da janela do GPT-4o) |

Usar apenas ~11% da janela disponível é intencional: mantém latência baixa, custo controlado e evita context rot.

### 2. Número de chunks e posicionamento

- **Recuperação:** O pipeline buscará os **top-10 chunks** por similaridade.
- **Reranking:** Após recuperação, aplica-se um reranker (ex: cross-encoder) para selecionar os **top-5 chunks** mais relevantes para a pergunta específica. Os 5 chunks finais são os que entram no contexto.
- **Posicionamento:** Para mitigar o efeito *lost in the middle*, os chunks são posicionados no prompt na seguinte ordem: o chunk de maior score fica **primeiro**, o segundo maior fica **último**, e os demais ficam no meio. Isso garante que os dois chunks mais relevantes estejam nas posições de maior atenção do modelo.

### 3. Perguntas multi-domínio

Quando a pergunta ativa múltiplos domínios, o reranker naturalmente seleciona chunks de fontes diferentes. Não há lógica especial de "detecção de domínio" — a diversidade de chunks é um resultado esperado do processo de retrieval + reranking. O system prompt instrui o modelo a integrar informações de múltiplas fontes e citar cada fonte separadamente.

### 4. Gerenciamento do histórico no Teams

O histórico de conversa na sessão do Teams será gerenciado com **janela deslizante de 4K tokens**: apenas as últimas N mensagens que caibam nesse orçamento são incluídas no contexto. Mensagens mais antigas são descartadas do contexto (mas podem ser armazenadas em log para auditoria).

Adicionalmente, cada nova pergunta é tratada de forma **semi-independente**: os chunks recuperados são sempre buscados com base na pergunta atual, não no histórico completo. O histórico serve apenas para desambiguação (ex: "e para o cliente Silver?" referencia o contexto anterior), não como fonte de informação.

---

## Consequências

**Positivas:**
- Contexto enxuto (14.5K tokens) mantém latência baixa e custo previsível.
- O reranking reduz o risco de chunks irrelevantes ou de versões erradas de documentos entrarem no contexto.
- A janela deslizante de histórico previne context rot em sessões longas no Teams.
- O posicionamento estratégico de chunks mitiga o efeito *lost in the middle* de forma determinística.

**Negativas:**
- Limitar a 5 chunks pode ser insuficiente para perguntas muito complexas que cruzam muitos domínios simultaneamente.
- O reranker adiciona latência extra (~100-300ms) e complexidade operacional ao pipeline.
- A janela deslizante de histórico significa que o modelo pode "esquecer" contexto de perguntas anteriores na mesma sessão — o atendente precisa ser informado disso.
- Perguntas que dependem de tabelas grandes (ex: tabela de frete com 15+ colunas) podem não ser bem atendidas com chunks de 500 tokens — o chunk pode cortar a tabela no meio.

---

## Alternativas Consideradas e Descartadas

### Usar a janela inteira do GPT-4o (128K tokens) — Descartada

A ideia de "jogar tudo no contexto" é intuitivamente atraente mas tecnicamente problemática. Primeiro, a base tem 12M tokens — nem a janela inteira seria suficiente para todos os documentos. Segundo, contextos grandes aumentam proporcionalmente a latência e o custo. Terceiro, e mais importante, o GPT-4o não processa 128K tokens com atenção uniforme — a qualidade da resposta degrada em contextos muito longos (*context rot*). Um contexto enxuto e bem curado produz respostas melhores que um contexto grande e ruidoso.

### Sem reranking — usar direto os top-N chunks por similaridade — Descartada

Similaridade por embedding (busca vetorial) é boa para encontrar chunks "sobre o mesmo tema", mas não é boa para identificar qual chunk responde especificamente a pergunta. Exemplo: para "qual o prazo de devolução para carga perigosa?", um sistema sem reranker pode trazer chunks sobre devolução em geral (alta similaridade semântica) e perder o chunk específico sobre a exceção de carga perigosa. O reranker resolve isso com custo operacional pequeno.

### Histórico completo da sessão no contexto — Descartada

Manter o histórico completo da sessão no contexto garante continuidade, mas o histórico cresce indefinidamente e eventualmente domina o orçamento de contexto — deixando menos espaço para os chunks da pergunta atual. Isso é exatamente o *context rot*: o modelo começa a basear respostas no histórico em vez da documentação. A janela deslizante é o trade-off correto: mantém continuidade suficiente para desambiguação sem sacrificar o espaço de chunks.
