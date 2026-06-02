# ADR-0003: Tratamento de Documentos Contraditórios

## Status: Proposto

---

## Contexto

A base documental da NovaTech contém versões conflitantes de documentos. O caso mais claro identificado no discovery é o PROC-042 vs PROC-042-v2: mesma numeração, multiplicadores de frete diferentes, sem indicação de qual é o vigente. A equipe de atendimento resolve isso hoje "perguntando para quem sabe" — o que é exatamente o problema que o assistente precisa eliminar.

Se o pipeline de RAG não tratar esse problema explicitamente, os dois cenários mais prováveis são:

1. **O retriever traz chunks das duas versões para a mesma query.** O LLM tenta sintetizar as duas e gera uma resposta que mistura multiplicadores das duas versões — parecendo correta, mas sendo factualmente errada.
2. **O retriever traz apenas uma das versões — mas não necessariamente a correta.** A similaridade semântica não distingue versões; o chunk mais similar pode ser o da versão obsoleta.

Ambos os cenários são perigosos porque a resposta parece confiante e bem fundamentada. O atendente não tem como perceber o erro sem consultar o documento original.

**Opções consideradas:**

1. Manter apenas a versão mais recente no índice (exclusão da versão obsoleta na ingestão)
2. Manter ambas as versões com metadado de vigência e instrução ao modelo para priorizar a mais recente
3. Delegar a decisão ao LLM com instrução no prompt

---

## Decisão

Adotaremos a **Opção 1: manter apenas a versão vigente no índice**, com um processo de curadoria de documentos na camada de ingestão.

**Como funciona na prática:**

- Na ingestão, cada documento recebe metadados obrigatórios: `documento_id`, `versao`, `data_vigencia`, `status` (vigente | obsoleto | em_revisão).
- Apenas documentos com `status = vigente` são indexados no Azure AI Search.
- Documentos obsoletos são arquivados em storage separado (fora do índice), mantendo rastreabilidade histórica.
- O processo de publicação de novos documentos pela NovaTech deve incluir a marcação explícita do documento anterior como obsoleto — isso precisa ser acordado com as 3 áreas responsáveis (Operações, Compliance, Comercial) antes do go-live.

**Pré-condição crítica:** Esta decisão só funciona se a NovaTech estabelecer um processo formal de versionamento antes da primeira ingestão. Sem esse processo, não é possível determinar automaticamente qual versão é a vigente — e a decisão volta para o humano.

---

## Consequências

**Positivas:**
- Elimina na raiz o risco de o modelo misturar versões — se apenas uma versão está no índice, o problema não existe.
- Respostas mais confiáveis e auditáveis: cada chunk tem metadado de vigência verificável.
- Pipeline de retrieval mais simples — não precisa de lógica especial para lidar com contradições em tempo de query.
- Comportamento determinístico: o modelo sempre responde com base na versão vigente, sem depender de instrução probabilística.

**Negativas:**
- Requer acordo prévio com a NovaTech sobre processo de versionamento — é um pré-requisito humano, não técnico.
- Se o processo de publicação falhar (alguém publica v3 sem marcar v2 como obsoleta), o problema reaparece silenciosamente — o pipeline não detecta automaticamente que existe contradição.
- Documentos sem metadados de vigência claros (como o FAQ-Atendimento, que é informal) precisam de curadoria manual antes da ingestão.
- Perda de acesso ao histórico de versões via assistente — atendentes que precisarem consultar versões anteriores terão que ir ao SharePoint diretamente.

---

## Alternativas Consideradas e Descartadas

### Manter ambas as versões com metadado de vigência e instrução ao modelo — Descartada

A ideia é atraente: manter o histórico completo e instruir o modelo a "sempre usar a versão com data_vigencia mais recente". O problema é que essa instrução é **probabilística** — o modelo seguirá a instrução na maioria das vezes, mas não em todas. Em um domínio onde multiplicadores de frete errados geram cobranças incorretas a clientes, "na maioria das vezes" não é aceitável. Além disso, se o retriever trouxer chunks das duas versões, o modelo recebe informação contraditória no contexto e precisa resolver o conflito — adicionando um passo cognitivo que aumenta o risco de erro.

Essa abordagem só faria sentido se houvesse um requisito explícito de mostrar o histórico de versões ao atendente — o que não foi identificado no discovery.

### Delegar a decisão ao LLM com instrução no prompt — Descartada

A pior das três opções. Delegar ao LLM significa confiar que o modelo identificará, por conta própria, que dois chunks são versões do mesmo documento e escolherá o correto. LLMs não têm essa capacidade de forma confiável — eles não "sabem" que PROC-042 e PROC-042-v2 são o mesmo documento em versões diferentes a menos que isso esteja explícito nos metadados. E mesmo com metadados, a decisão continuaria sendo probabilística. Contradições no contexto são uma das causas mais comuns de alucinação — o modelo tenta reconciliar informações incompatíveis e gera algo que não corresponde a nenhuma das fontes.
