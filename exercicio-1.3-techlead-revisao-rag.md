# Exercício 1.3 — Tech Lead: Revisão Crítica de Proposta de RAG

---

## Proposta original do desenvolvedor júnior

> *"Vamos usar Azure AI Search com embeddings do ada-002. Todos os documentos serão indexados num único índice. Chunking fixo de 512 tokens sem overlap. O LLM recebe os 3 chunks mais similares. Usaremos GPT-4o para geração. O pipeline de ingestão roda manualmente quando alguém lembra de atualizar."*

---

## Parte 1 — Revisão do Tech Lead (feita antes de consultar IA)

### Problema 1: Chunking fixo de 512 tokens sem overlap perde contexto nas fronteiras

Chunks de tamanho fixo cortam o conteúdo em posições arbitrárias, sem respeitar a estrutura do documento. Na documentação da NovaTech, isso é crítico: a tabela de multiplicadores regionais do PROC-042-v2 pode ser cortada no meio, separando o cabeçalho das linhas de dados. O atendente recebe um chunk com "Região | Multiplicador" e outro com "Sul | 1.3 | Sudeste | 1.1..." — sem que o reranker consiga reconhecer que são partes do mesmo conteúdo.

A ausência de overlap agrava o problema: quando uma informação relevante cai exatamente na fronteira entre dois chunks, ela pode estar incompleta em ambos.

**Alternativa proposta:** Chunking por seção semântica (respeitando cabeçalhos Markdown/HTML) com overlap de 10-15% entre chunks adjacentes. Para tabelas, manter a tabela inteira em um único chunk, mesmo que ultrapasse 512 tokens.

---

### Problema 2: Apenas 3 chunks é insuficiente para perguntas multi-domínio

O assistente da NovaTech atenderá perguntas que cruzam múltiplos domínios simultaneamente. Exemplo real do cenário: *"Cliente Gold quer devolver carga perigosa de 600kg — qual o prazo, o custo do frete reverso e o SLA do chamado?"* Essa pergunta ativa POL-001 (devolução), PROC-042-v2 (frete especial) e SLA-2024 (atendimento Gold) — pelo menos 5-6 chunks relevantes. Com limite de 3 chunks, o modelo receberá apenas parte do contexto necessário e produzirá respostas incompletas ou incorretas.

**Alternativa proposta:** Recuperar os top-10 por similaridade e aplicar reranking (cross-encoder) para selecionar os top-5 mais relevantes para a pergunta específica. O orçamento de 5 chunks ainda é conservador o suficiente para manter o contexto enxuto.

---

### Problema 3: Índice único para todos os documentos mistura versões contraditórias

Com todos os documentos num único índice sem metadados de vigência, o Azure AI Search pode retornar chunks do PROC-042 v1 e do PROC-042-v2 para a mesma pergunta sobre multiplicadores de frete. O modelo recebe multiplicadores contraditórios (Norte: 1.6 vs 1.8) no mesmo contexto e tenta sintetizá-los — produzindo uma resposta que parece correta mas usa valores errados. Não há como o modelo saber qual versão é vigente sem essa informação nos metadados.

**Alternativa proposta:** Adicionar metadados obrigatórios em cada chunk: `documento_id`, `versao`, `data_vigencia`, `status` (vigente | obsoleto). Filtrar o índice por `status = vigente` antes do retrieval. Conforme ADR-0003, manter apenas a versão vigente no índice ativo.

---

### Problema 4: Ingestão manual é um risco operacional garantido

"Quando alguém lembra de atualizar" não é um processo — é a ausência de processo. A documentação da NovaTech é atualizada mensalmente por 3 áreas diferentes (Operações, Compliance, Comercial) sem processo unificado. Em produção, isso significa: novos documentos publicados que ficam dias ou semanas fora do índice; o assistente responde com informações desatualizadas com total confiança; e nenhum mecanismo de alerta quando isso acontece. O risco é especialmente alto em documentos como SLA-2024, onde prazos contratuais são comprometidos se o assistente usar versão antiga.

**Alternativa proposta:** Indexer automático do Azure AI Search configurado para o SharePoint Online — reindexação em até 24h após publicação. Para Confluence e planilhas, pipeline agendado via Azure Functions (execução diária). Alertas no Azure Monitor quando a ingestão falhar.

---

## Parte 2 — Revisão conduzida com o Claude (IA como par de revisão)

*O prompt fornecido ao Claude:*

> "Revise criticamente esta proposta de arquitetura de RAG para um assistente de atendimento de empresa de logística com ~1.250 documentos: 'Azure AI Search com embeddings do ada-002. Todos os documentos indexados num único índice. Chunking fixo de 512 tokens sem overlap. LLM recebe os 3 chunks mais similares. GPT-4o para geração. Pipeline de ingestão roda manualmente quando alguém lembra de atualizar.' Identifique problemas técnicos concretos. A base tem documentos contraditórios (duas versões do mesmo procedimento de frete) e documentos informais sem validação (FAQ escrito por atendentes)."

*Problemas identificados pelo Claude:*

### Problema A (Claude): ada-002 pode não ser o embedding mais adequado para este domínio

O `text-embedding-ada-002` é um modelo de embedding genérico. Para documentação técnica de logística com termos específicos (CT-e, ANTT, multiplicadores regionais, fator de peso), um modelo de embedding especializado ou fine-tunado pode capturar melhor a similaridade semântica entre a pergunta do atendente e os chunks. Exemplo: a pergunta "quanto custa o frete para Manaus acima de 500 quilos" tem baixa similaridade lexical com "Multiplicadores regionais (novembro/2023): Norte 1.8" — um modelo genérico pode ranquear esse chunk abaixo de chunks menos relevantes que usam linguagem mais próxima da pergunta.

**Alternativa proposta pelo Claude:** Avaliar `text-embedding-3-large` (mais recente e geralmente superior ao ada-002) ou modelos fine-tunados para domínio logístico. Testar com o conjunto de perguntas do Anexo B como benchmark antes de decidir.

---

### Problema B (Claude): FAQ informal indexado com mesma prioridade que documentos normativos

O FAQ-Atendimento é explicitamente marcado como "não validado por Compliance ou Operações" e contém informações que contradizem ou complementam documentos formais de forma não oficial. Se o FAQ é indexado com o mesmo peso que POL-001 ou PROC-042-v2, o modelo pode citar o FAQ como fonte autoritativa para informações críticas — como fez no caso simulado da "carga perigosa com frete expresso" (FAQ item 32), que não tem respaldo documental formal.

**Alternativa proposta pelo Claude:** Indexar o FAQ com metadado `tipo_documento = informal` e adicionar instrução no system prompt: "Quando a única fonte disponível for o FAQ-Atendimento, sinalize explicitamente que a informação é baseada em prática informal e recomende confirmação com o supervisor antes de repassar ao cliente."

---

### Problema C (Claude): Ausência de tratamento para perguntas sem resposta na base

A proposta não define o que acontece quando nenhum chunk relevante é encontrado. Com similaridade por embedding, o sistema sempre retorna os N chunks "mais similares" — mesmo que a similaridade seja baixa e os chunks sejam irrelevantes. O modelo recebe contexto irrelevante e tenta gerar uma resposta, produzindo alucinação com aparência de resposta fundamentada. Isso é especialmente perigoso para perguntas sobre frete padrão (abaixo de 500kg), que não têm cobertura na base.

**Alternativa proposta pelo Claude:** Definir um threshold mínimo de score de similaridade. Se nenhum chunk superar o threshold (ex: 0.75 de cosine similarity), o pipeline não envia chunks ao LLM — envia apenas a instrução de escalação. Isso transforma um possível caso de alucinação em uma resposta conservadora e correta.

---

### Problema D (Claude): Sem estratégia de monitoramento de qualidade em produção

A proposta não menciona como será detectado quando o assistente está respondendo mal. Sem logging de queries + chunks + respostas, não há como identificar padrões de falha, chunks que causam confusão consistente, ou degradação de qualidade após atualização de documentos.

**Alternativa proposta pelo Claude:** Implementar logging de todas as queries com: pergunta, chunks recuperados com scores, resposta gerada, e flag de feedback do atendente ("resposta útil / não útil"). Revisar o painel semanalmente nas primeiras 4 semanas de produção.

---

## Parte 3 — Comparação entre revisões

| Problema | Fonte | Avaliação |
|---|---|---|
| Chunking fixo sem overlap perde contexto | Tech Lead | Problema central — diretamente ligado à qualidade das respostas para tabelas e seções longas |
| Apenas 3 chunks insuficiente para multi-domínio | Tech Lead | Crítico para o cenário real da NovaTech onde perguntas cruzam SLA + frete + devolução |
| Índice único mistura versões contraditórias | Tech Lead | O mais urgente — causa alucinação silenciosa com aparência de resposta correta |
| Ingestão manual é risco operacional garantido | Tech Lead | Problema de processo, não técnico — mas igualmente crítico para a qualidade em produção |
| ada-002 pode não ser ideal para o domínio | Claude | Válido, mas de menor prioridade para v1 — a diferença de qualidade entre ada-002 e text-embedding-3-large é menor que os outros problemas |
| FAQ indexado com mesmo peso que documentos normativos | Claude | Excelente ponto — não havia considerado o risco de o modelo citar o FAQ como fonte autoritativa |
| Ausência de threshold de similaridade | Claude | Crítico — sem isso, perguntas sem cobertura geram alucinação em vez de escalação |
| Sem monitoramento em produção | Claude | Importante para v1, mas geralmente identificado na fase de operação — menos urgente para o design inicial |

**O que o Claude identificou que o Tech Lead não viu:**
- O risco específico do FAQ informal ser tratado como fonte de mesma autoridade que documentos normativos.
- A necessidade de threshold de similaridade para evitar que perguntas sem cobertura gerem alucinação.

**O que o Tech Lead identificou que o Claude não mencionou:**
- O impacto concreto do chunking fixo em tabelas (corte no meio de linhas de dados).
- O problema de processo da ingestão manual — o Claude focou em aspectos técnicos do pipeline, mas o risco de processo humano é igualmente real.

---

## Parte 4 — Proposta Reescrita

> **Proposta revisada — NovaTech Assistente de Atendimento, Pipeline de RAG v1**

**Stack:**
- Azure AI Search (índice vetorial + hybrid search)
- Azure Document Intelligence (extração e OCR)
- `text-embedding-3-large` para embeddings (substituindo ada-002)
- LangChain para orquestração de retrieval e reranking
- GPT-4o para geração (via Azure OpenAI)

**Ingestão e indexação:**
- Indexer automático do Azure AI Search para SharePoint Online — reindexação em até 24h após publicação de novo documento.
- Pipeline agendado via Azure Functions para Confluence e planilhas (execução diária, com alertas de falha no Azure Monitor).
- Cada documento recebe metadados obrigatórios na ingestão: `documento_id`, `versao`, `data_vigencia`, `status` (vigente | obsoleto), `tipo_documento` (normativo | informal).
- Apenas documentos com `status = vigente` são indexados no índice ativo. Documentos obsoletos vão para índice de arquivo (sem participar do retrieval).

**Chunking:**
- Chunking por seção semântica, respeitando estrutura do documento (cabeçalhos Markdown/H1-H3).
- Overlap de 10% entre chunks adjacentes para preservar contexto nas fronteiras.
- Tabelas e listas são mantidas inteiras em um único chunk, mesmo que ultrapassem o tamanho-alvo de 500 tokens.
- Chunks recebem metadado `tipo_conteudo` (texto | tabela | lista) para uso futuro em estratégias de retrieval diferenciadas.

**Retrieval e reranking:**
- Azure AI Search retorna os top-10 chunks por hybrid search (vetorial + keyword).
- Threshold mínimo de cosine similarity: 0.70. Chunks abaixo do threshold são descartados.
- Se nenhum chunk superar o threshold: pipeline não envia chunks ao LLM — envia instrução de escalação diretamente.
- LangChain aplica reranking com cross-encoder nos chunks que passaram pelo threshold, selecionando os top-5 para o contexto.
- Chunks do FAQ-Atendimento (`tipo_documento = informal`) recebem penalidade de score no reranking — só entram no top-5 se não houver chunk normativo com score suficiente para a pergunta.

**Montagem de contexto:**
- Orçamento total por query: ~6.600 tokens (conforme Exercício 1.2).
- Posicionamento de chunks: maior score no início, segundo maior no fim (mitiga *lost in the middle*).
- Histórico de conversa: janela deslizante de 4 turnos (~2.000 tokens). Cortado para 2 turnos se orçamento estiver em risco.

**Geração:**
- GPT-4o com temperature=0 (respostas determinísticas para o mesmo input).
- System prompt v1.0 conforme definido no Exercício 1.2.
- Camada de enforcement determinístico pós-geração: verificação de citação de fonte, blocklist de termos proibidos, verificação de tamanho.

**Monitoramento:**
- Logging de todas as queries: pergunta, chunks recuperados com scores, resposta gerada, timestamp.
- Flag de feedback do atendente ("útil / não útil") integrado ao Teams.
- Revisão semanal do painel de qualidade nas primeiras 4 semanas de produção.
- Alerta automático quando taxa de respostas "não útil" superar 15% em 24h.
