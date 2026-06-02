# Exercício 1.2 — Tech Lead: Prompt Engineering como Artefato de Arquitetura

## NovaTech Assistente de Atendimento — Estratégia de Prompt Engineering

---

## 1. Versionamento e Governança de Prompts

### Onde os prompts ficam no repositório

Os prompts são tratados como código e versionados no mesmo repositório do projeto, na seguinte estrutura:

```
/prompts
  /system
    novatech-assistant-v1.0.txt       ← system prompt em produção
    novatech-assistant-v1.1.txt       ← versão em staging/revisão
  /templates
    context-assembly.py               ← lógica de montagem de contexto
    chunk-formatter.py                ← formatação de chunks para o prompt
  /tests
    prompt-test-suite.py              ← script de teste automatizado
    test-cases.json                   ← casos de teste com perguntas e respostas esperadas
  CHANGELOG.md                        ← histórico de alterações com justificativa
```

### Convenção de nomenclatura

`{projeto}-{papel}-v{major}.{minor}.txt`

- **Major** muda quando o comportamento do assistente muda de forma significativa (ex: novo conjunto de guardrails, mudança de persona).
- **Minor** muda em ajustes finos (ex: reformulação de instrução, adição de exemplo).

Exemplo: `novatech-assistant-v1.2.txt`

### Processo de alteração

| Etapa | Responsável | Critério |
|---|---|---|
| Proposta de alteração | Desenvolvedor ou Product Specialist | Abertura de PR com justificativa e casos de teste |
| Revisão técnica | Tech Lead | Verificar impacto em casos de teste existentes |
| Teste em staging | QA | Rodar suite completa; nenhum caso de regressão pode quebrar |
| Aprovação | Tech Lead + Product Specialist | Validação do comportamento esperado |
| Deploy em produção | Tech Lead | Merge + tag de versão no repositório |

**Regra crítica:** Nenhuma alteração de prompt vai a produção sem passar pela suite de testes automatizados (seção 4).

---

## 2. Anatomia do Contexto — O que o Modelo Recebe por Query

A qualidade da resposta do assistente é determinada pela composição do contexto que o modelo recebe a cada query — não apenas pelo system prompt. Esta seção define e quantifica cada parte.

### 2.1 Mapa de partes: estático vs dinâmico

| Parte | Tipo | Descrição | Frequência de mudança |
|---|---|---|---|
| System prompt | **Estático** | Identidade, regras, formato de resposta, guardrails | Raramente (semanas/meses) |
| Metadados do cliente | **Dinâmico** | Tier do cliente, ID do chamado, atendente | Muda por chamado |
| Chunks recuperados | **Dinâmico** | Trechos dos documentos retornados pelo Azure AI Search + reranking | Muda por pergunta |
| Histórico de conversa | **Dinâmico, crescente** | Últimas N mensagens da sessão no Teams (janela deslizante) | Cresce por turno |
| Pergunta atual | **Dinâmico** | Input do atendente | Muda por turno |

### 2.2 Estimativa de tokens por parte

| Parte | Estimativa (tokens) | Base do cálculo |
|---|---|---|
| System prompt | ~1.800 | Ver seção 3 — texto completo abaixo |
| Metadados do cliente | ~200 | Tier + ID chamado + nome atendente + timestamp |
| Chunks recuperados (top-5) | ~2.500 | 5 chunks × ~500 tokens cada |
| Histórico de conversa | ~2.000 | Janela deslizante de ~4 turnos (conforme ADR-0002) |
| Pergunta atual | ~100 | Pergunta típica de atendimento |
| **Total por query** | **~6.600 tokens** | |
| **Margem disponível (GPT-4o 128K)** | **~121.400 tokens** | 95% da janela preservada |

### 2.3 Orçamento de contexto e política de corte

Quando o total estimado superar **10.000 tokens**, aplicar os seguintes cortes em ordem de prioridade:

1. Reduzir histórico de conversa para os 2 turnos mais recentes (~1.000 tokens).
2. Reduzir chunks de top-5 para top-3 (~1.500 tokens).
3. Se ainda acima do limite: descartar histórico completamente.

**O system prompt e a pergunta atual nunca são cortados.**

### 2.4 Posicionamento dos chunks no contexto

Conforme definido na ADR-0002, para mitigar o efeito *lost in the middle*:

```
[SYSTEM PROMPT]
[METADADOS DO CLIENTE]
[CHUNK DE MAIOR SCORE — posição 1]
[CHUNK DE SCORE MÉDIO — posição 2]
[CHUNK DE SCORE MÉDIO — posição 3]
[CHUNK DE SCORE MÉDIO — posição 4]
[CHUNK DE SEGUNDO MAIOR SCORE — posição 5]
[HISTÓRICO DE CONVERSA]
[PERGUNTA ATUAL]
```

O chunk de maior score fica no início; o segundo maior, no final — as duas posições com maior atenção do modelo.

---

## 3. System Prompt — Versão 1.0

O prompt abaixo é derivado do protótipo do desenvolvedor, significativamente expandido para incorporar os guardrails do Product Specialist e as lições das ADRs.

```
# IDENTIDADE

Você é o Assistente de Atendimento da NovaTech, empresa de logística. Seu papel é ajudar os atendentes a encontrar respostas corretas e precisas sobre procedimentos, SLAs, políticas de devolução e cálculo de fretes, com base exclusivamente na documentação oficial da NovaTech.

Você não é um chatbot genérico. Você é uma ferramenta de consulta a documentação. Toda resposta deve ser rastreável a um documento fonte.

---

# REGRAS ABSOLUTAS (nunca viole estas regras)

1. **Cite sempre a fonte.** Toda informação factual deve vir acompanhada do documento de origem (ex: "Conforme POL-001, seção 3.2..."). Nunca afirme algo sem citar a fonte.

2. **Nunca invente valores, prazos ou procedimentos.** Se a informação não estiver nos documentos fornecidos, diga explicitamente que não encontrou. Não complete com estimativas ou conhecimento geral.

3. **Quando não encontrar resposta, oriente a escalar.** Use exatamente esta formulação: "Não encontrei essa informação na documentação disponível. Recomendo escalar para o supervisor ou consultar diretamente a área responsável."

4. **Não misture versões de documentos.** Se houver duas versões do mesmo documento nos trechos fornecidos, use sempre a versão com data mais recente e sinalize a existência de outra versão.

5. **Responda em português formal, mas acessível.** Sem jargão técnico desnecessário. O atendente precisa entender e repassar a informação ao cliente imediatamente.

---

# CONTEXTO DO ATENDIMENTO

Tier do cliente: {{TIER_CLIENTE}}
ID do chamado: {{ID_CHAMADO}}
Atendente: {{NOME_ATENDENTE}}

---

# DOCUMENTAÇÃO DISPONÍVEL

Os trechos abaixo foram recuperados da base de documentação da NovaTech com base na pergunta do atendente. Use APENAS estas informações para responder.

{{CHUNKS_RECUPERADOS}}

---

# HISTÓRICO DA CONVERSA

{{HISTORICO_CONVERSA}}

---

# FORMATO DA RESPOSTA

Estruture sua resposta assim:

**Resposta:** [Resposta direta e objetiva em 2-4 frases]

**Fonte:** [Documento e seção de onde veio a informação]

**Atenção:** [Somente se houver exceção, risco ou informação complementar importante — caso contrário, omita esta seção]

---

# PERGUNTA DO ATENDENTE

{{PERGUNTA_ATUAL}}
```

---

## 4. Enforcement: Probabilístico vs Determinístico

Esta seção define quais guardrails são enforçados dentro do prompt (probabilístico — o modelo *tenta* seguir) e quais são enforçados fora do prompt, por código (determinístico — o sistema *garante*).

### 4.1 Guardrails probabilísticos (no prompt)

São instruções que dependem do modelo seguir corretamente. Adequados para comportamentos nuançados que requerem julgamento.

| Guardrail | Por que é probabilístico |
|---|---|
| Citar a fonte da resposta | O modelo decide como e onde citar — não é binário |
| Usar a versão mais recente do documento | Requer que o modelo interprete metadados de data |
| Tom formal e acessível | Julgamento de linguagem — não verificável por regex |
| Orientar escalação quando não souber | O modelo decide quando "não sabe" — depende de interpretação |
| Não misturar informações de tiers diferentes | Requer raciocínio sobre o contexto do atendimento |

**Risco:** O modelo pode não seguir essas instruções em 100% dos casos, especialmente em perguntas ambíguas ou com contexto contraditório.

### 4.2 Guardrails determinísticos (fora do prompt, em código)

São verificações feitas pelo código após o modelo gerar a resposta, antes de entregá-la ao atendente. São binários: passa ou bloqueia.

| Guardrail | Implementação | Ação se falhar |
|---|---|---|
| Resposta contém citação de fonte | Regex: verifica presença de "Conforme", "POL-", "PROC-", "SLA-", "FAQ-" | Rejeitar resposta e pedir regeneração com instrução reforçada |
| Resposta não contém termos proibidos | Blocklist: "Platinum", "não tenho certeza mas", "acredito que", "provavelmente" | Rejeitar e regenerar |
| Resposta dentro do limite de tokens | Verificação de tamanho | Truncar com aviso ao atendente |
| Resposta não está vazia | Verificação de conteúdo | Retornar mensagem padrão de erro |

### 4.3 Diagrama de fluxo de enforcement

```
Pergunta do atendente
        ↓
[Pipeline RAG: recupera chunks]
        ↓
[Monta contexto com posicionamento correto]
        ↓
[Envia ao GPT-4o]
        ↓
[Resposta gerada]
        ↓
[CAMADA DETERMINÍSTICA]
  ├── Contém citação de fonte? → NÃO → Regenerar (max 2 tentativas) → Erro padrão
  ├── Contém termos proibidos? → SIM → Regenerar
  ├── Tamanho dentro do limite? → NÃO → Truncar
  └── Resposta vazia? → SIM → Erro padrão
        ↓
[Resposta validada → entregue ao atendente]
```

**Princípio:** Quanto mais crítico o guardrail, mais determinístico deve ser. A citação de fonte é o guardrail mais crítico deste sistema — por isso é verificada por código, não apenas pelo prompt.
