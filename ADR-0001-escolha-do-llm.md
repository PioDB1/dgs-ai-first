# ADR-0001: Escolha do Modelo de LLM para o Assistente de Atendimento NovaTech

## Status: Aceito

---

## Contexto

A NovaTech contratou a DB1 para construir um assistente de IA que permita à equipe de atendimento (45 pessoas, ~320 chamados/dia) consultar documentação interna em linguagem natural. O assistente será integrado ao ambiente Microsoft da NovaTech (Teams + SharePoint) e precisa estar em produção em 3 meses.

**Restrições e forças que atuam nesta decisão:**

- **Volume estimado de uso:** ~192 queries/dia com consulta a documentação (320 chamados × 60%). Considerando uma média de 2-3 perguntas por chamado, estima-se ~400-600 queries/dia ao LLM.
- **Orçamento de contexto por query:** A base documental tem ~12M tokens no total. Cada query ao LLM receberá: system prompt (~2K tokens) + chunks recuperados (~3-5 chunks × 500 tokens = 1.5-2.5K tokens) + pergunta (~100 tokens) + metadados do cliente (~200 tokens). Total estimado: ~4-5K tokens por query de entrada.
- **Requisito de não alucinação:** O assistente não pode inventar prazos, valores ou procedimentos. A documentação da NovaTech tem versões contraditórias (ex: PROC-042 vs PROC-042-v2), o que aumenta o risco de respostas mistas se o modelo não seguir estritamente os chunks fornecidos.
- **Stack existente:** A NovaTech tem licenças Microsoft 365 E3 e está disposta a provisionar Azure AI Services.
- **Sensibilidade dos dados:** Documentação interna de logística com informações operacionais. Não há dados pessoais de clientes finais nas queries, mas há informações confidenciais de procedimentos e SLAs.

**Opções consideradas:**
1. Azure OpenAI Service (GPT-4o)
2. Claude via API (Anthropic)
3. Modelos open-source self-hosted via Ollama (ex: Llama 3, Mistral)

---

## Decisão

Adotaremos o **Azure OpenAI Service com o modelo GPT-4o** como LLM para geração de respostas do assistente.

O pipeline de RAG utilizará **Azure AI Search** para retrieval de chunks, com o GPT-4o recebendo os chunks recuperados como contexto a cada query. Toda a infraestrutura ficará dentro do tenant Azure da NovaTech.

---

## Análise das Alternativas

### Opção 1 — Azure OpenAI Service (GPT-4o)

**Janela de contexto:** 128K tokens. Suficiente para o orçamento estimado por query, com margem.

**Custo estimado:**
- GPT-4o: ~$2.50/1M tokens de input, ~$10/1M tokens de output (preços de referência).
- Estimando 600 queries/dia × 5K tokens de input + 500 tokens de output ≈ 3M tokens input/mês + 300K tokens output/mês.
- Custo estimado: ~$7.50 + $3.00 = ~$10-15/mês (baixo para o orçamento do projeto).

**Prós:**
- Integração nativa com Azure AI Search, Teams e SharePoint via Microsoft ecosystem.
- Modelo hospedado em infraestrutura Azure — facilita compliance e governança da NovaTech.
- SLA de disponibilidade garantido pela Microsoft.
- Suporte a fine-tuning e system prompts avançados.

**Contras:**
- Dependência de vendor Microsoft/OpenAI.
- Latência variável em horários de pico.
- Preços podem mudar; custo escala com volume.

---

### Opção 2 — Claude via API (Anthropic)

**Janela de contexto:** 200K tokens (Claude 3.5+). A maior janela disponível comercialmente.

**Custo estimado:**
- Claude Sonnet: ~$3/1M tokens de input, ~$15/1M tokens de output.
- Estimando mesmo volume: ~$9 + $4.50 = ~$13-18/mês.

**Prós:**
- Maior janela de contexto — relevante se conversas no Teams ficarem longas.
- Reconhecidamente forte em seguir instruções e respeitar guardrails (menos tendência a "ajudar demais" inventando respostas).
- Boa performance em tarefas de citação e recuperação de informação estruturada.

**Contras:**
- Não tem integração nativa com o ecossistema Azure/Microsoft.
- Adiciona um vendor externo além da Microsoft (compliance, contratos, dados saindo para a Anthropic).
- Requer mais esforço de integração com Teams e SharePoint.

---

### Opção 3 — Modelos open-source self-hosted (Ollama + Llama 3 / Mistral)

**Janela de contexto:** Varia. Llama 3.1: 128K tokens. Modelos menores: 8-32K tokens.

**Custo estimado:**
- Custo de infraestrutura Azure para hospedar (VM com GPU): ~$500-1500/mês dependendo da instância.
- Custo operacional de manutenção do modelo.

**Prós:**
- Dados nunca saem da infraestrutura da NovaTech — máximo controle e privacidade.
- Sem custo por token após infraestrutura provisionada.
- Sem dependência de vendors externos para o modelo em si.

**Contras:**
- Performance inferior ao GPT-4o e Claude Sonnet para tarefas de instrução complexa e citação de fontes.
- Custo de infraestrutura e operação supera o custo por token dos modelos gerenciados no volume estimado.
- Requer expertise de MLOps que a equipe DB1 precisaria alocar.
- Risco maior de alucinação em modelos menores — crítico dado o requisito do projeto.

---

## Consequências

**Positivas:**
- Integração com Teams e SharePoint via conectores nativos Microsoft, reduzindo esforço de desenvolvimento de integração.
- Dados de atendimento e documentação interna permanecem dentro do tenant Azure da NovaTech — sem necessidade de negociação contratual adicional com vendors externos.
- A NovaTech pode gerenciar acesso, logs e auditoria pelo Azure Portal, usando ferramentas que seu time de TI já conhece.
- Custo operacional estimado em $10-15/mês para o volume atual — margem grande antes de custo se tornar relevante.
- SLA de disponibilidade do Azure OpenAI (99.9%) adequado para uso interno em horário comercial.

**Negativas:**
- Dependência dupla de vendor: Microsoft para a plataforma e OpenAI para o modelo. Uma degradação de qualidade do GPT-4o afeta o projeto sem que haja controle sobre o modelo.
- Janela de contexto de 128K tokens, embora suficiente para o cenário atual, pode se tornar limitante se o volume de chunks necessários por query crescer ou se conversas no Teams ficarem muito longas.
- Preços por token estão sujeitos a alteração pela Microsoft/OpenAI — o custo atual baixo não é garantido a longo prazo.
- Fine-tuning com dados proprietários da NovaTech adiciona complexidade e custo se necessário no futuro.

---

## Processo de Validação — Devil's Advocate

Antes de aceitar esta decisão, o Tech Lead conduziu uma sessão de questionamento crítico para garantir que a escolha do Azure OpenAI não foi feita por conveniência, mas pelos motivos corretos. Os principais desafios levantados e suas respostas estão documentados abaixo.

**Desafio 1: "Você escolheu o vendor pelo ecossistema, não pelo modelo."**

Parcialmente válido. A integração com o ecossistema Microsoft é de fato um fator relevante — mas não o único. A análise comparativa direta entre GPT-4o e Claude (ver seção abaixo) mostra que, para os critérios que mais importam neste projeto (prazo, compliance contratual, integração), o Azure OpenAI se sustenta além da conveniência de vendor. O comportamento de guardrails é um ponto genuíno de risco que foi incorporado às consequências negativas e mitigado via decisão de system prompt rigoroso.

**Desafio 2: "O argumento de compliance é fraco — os dados trafegam para a OpenAI de qualquer forma."**

Correto tecnicamente. A distinção relevante não é "dados saem ou não saem do Azure", mas sim "quantos contratos jurídicos a NovaTech precisa aprovar". Com Azure OpenAI, o Microsoft Customer Agreement — que a NovaTech provavelmente já tem aprovado — cobre o processamento. Com a Anthropic, seria um novo processo jurídico. Em empresas de médio porte, esse processo pode levar semanas e comprometer o prazo.

**Desafio 3: "O custo de $10-15/mês está subestimado."**

Válido. O cálculo não considerou embeddings, retentativas, tráfego de desenvolvimento e crescimento de adoção. A estimativa foi revisada para 3-5x o valor inicial, chegando a ~$30-75/mês — ainda irrelevante para o orçamento do projeto, mas mais honesta.

**Desafio 4: "O atrito de integrar o Claude pode ser menor do que você assumiu."**

Investigado. A integração com Teams é via bot framework (agnóstico ao LLM) e com SharePoint é via indexer do Azure AI Search (também agnóstico ao LLM). O LLM recebe chunks via API REST em ambos os casos. O esforço adicional de integrar o Claude seria de 2-3 dias de desenvolvimento — menor do que o assumido inicialmente. Esse fato fortalece a posição do Claude como alternativa técnica, mas não altera a decisão final dado o critério de aprovação contratual.

---

## Comparativo Direto: Azure OpenAI (GPT-4o) vs Claude via API

Esta seção documenta a análise que levou à escolha entre as duas opções tecnicamente viáveis. A Opção 3 (open-source self-hosted) foi descartada antes desta etapa por custo de infraestrutura (~$500-1500/mês) e necessidade de perfil MLOps fora do escopo do projeto.

| Critério | Azure OpenAI (GPT-4o) | Claude via API (Anthropic) | Peso para este projeto |
|---|---|---|---|
| Integração com Teams/SharePoint | Nativa | Manual (~2-3 dias extra) | Alto — prazo de 3 meses |
| Comportamento de guardrails | Bom | Melhor | Alto — base com documentos contraditórios |
| Janela de contexto | 128K (suficiente) | 200K (excesso para o cenário atual) | Baixo |
| Custo mensal estimado | ~$30-75/mês | ~$40-90/mês | Baixo |
| Aprovação contratual/compliance | Provavelmente já aprovado | Novo processo jurídico | Alto — risco de prazo |
| Suporte enterprise | Microsoft SLA | Menor estrutura | Médio |
| Risco de degradação silenciosa do modelo | Presente (dependência dupla) | Presente | Médio — ambos têm o risco |

**Conclusão do comparativo:** O Claude apresenta vantagem técnica genuína em guardrails e janela de contexto. O Azure OpenAI vence em integração e aprovação contratual — dois fatores com peso alto dado o prazo e o perfil da NovaTech. A decisão é pelo Azure OpenAI com a ressalva explícita de que o system prompt precisa ser especialmente rigoroso para compensar a diferença de comportamento de guardrails entre os modelos.

---

## Alternativas Consideradas e Descartadas

### Claude via API (Anthropic) — Descartada

Tecnicamente competitiva e honestamente a melhor opção em comportamento de guardrails. Descartada pela combinação de dois fatores de alto peso para este projeto: (1) necessidade de aprovação contratual com um novo vendor, o que pode levar semanas em empresa de médio porte e comprometer o prazo; (2) esforço adicional de integração com Teams e SharePoint, ainda que pequeno (~2-3 dias), em um cronograma já apertado.

**Condição de revisão:** Se o prazo for estendido, se a NovaTech já tiver contrato com a Anthropic, ou se os guardrails do GPT-4o se mostrarem insuficientes em produção, esta alternativa deve ser reavaliada prioritariamente.

### Modelos open-source self-hosted (Ollama + Llama 3 / Mistral) — Descartada

Descartada por três razões independentes, qualquer uma já suficiente: custo de infraestrutura (~$500-1500/mês) supera em 30-100x o custo de API para o volume projetado; performance inferior em seguir instruções e citar fontes, crítica dado que documentação contraditória existe na base; e necessidade de expertise MLOps fora do escopo do projeto de 3 meses.

**Condição de revisão:** Se o volume crescer para dezenas de milhares de queries/dia, o custo de API se tornaria dominante e a equação mudaria.
