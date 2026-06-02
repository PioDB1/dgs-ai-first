# ADR-0004: Build vs Buy para o Pipeline de RAG

## Status: Aceito (revisado após devil's advocate)

---

## Contexto

O projeto precisa de um pipeline de RAG que ingira documentos das três fontes da NovaTech (SharePoint, Confluence, planilhas), crie embeddings, armazene num vector store, e recupere chunks relevantes a cada query. A decisão é se esse pipeline será construído com ferramentas open-source (build) ou se usaremos serviços gerenciados da Microsoft (buy).

**Forças que atuam nesta decisão:**

- **Prazo:** 3 meses para discovery + desenvolvimento + go-live. Tempo restrito favorece soluções que reduzem código a escrever e infraestrutura a operar.
- **Stack existente:** A NovaTech tem Microsoft 365 E3 e está disposta a provisionar Azure AI Services. O SharePoint — maior fonte de documentos (~800) — já está no ecossistema Microsoft.
- **Volume de documentação:** ~1.250 fontes (800 PDFs/DOCX + 400 páginas wiki + 50 planilhas). Não é um volume trivial, mas também não é big data — está bem dentro da capacidade de soluções gerenciadas.
- **Complexidade de conteúdo:** PDFs com tabelas complexas, documentos escaneados (~15% da base precisam de OCR), wiki com links internos, planilhas com fórmulas. Cada tipo exige extração diferente.
- **Equipe:** O projeto é da DB1. A equipe tem capacidade de desenvolvimento, mas alocar MLOps para operar infraestrutura de modelo não está no escopo.
- **Atualização contínua:** A documentação é atualizada mensalmente por 3 áreas diferentes. O pipeline de ingestão precisa ser reexecutado periodicamente — idealmente de forma automatizada.

**Opções consideradas:**

1. Build: LangChain/LlamaIndex + ChromaDB ou FAISS (open-source, self-hosted)
2. Buy: Azure AI Search + Azure OpenAI + Azure Document Intelligence (gerenciado, integrado)
3. Híbrido: Azure AI Search para ingestão/indexação + LangChain para orquestração de retrieval e reranking

---

## Decisão

Adotaremos a **Opção 3 — Arquitetura híbrida**: Azure AI Search + Azure Document Intelligence para a camada de dados (ingestão, extração, indexação), e **LangChain para orquestração de retrieval e reranking**.

Essa decisão foi revista em relação à proposta inicial (Opção 2 — buy puro) após identificar, no processo de devil's advocate, uma inconsistência com a ADR-0002: aquela ADR define reranking com cross-encoder como requisito para mitigar o efeito *lost in the middle*, e o reranker nativo do Azure AI Search não oferece flexibilidade suficiente para isso. A arquitetura híbrida resolve o conflito: o managed service cuida do que faz bem (ingestão, OCR, indexação, connector SharePoint), e o LangChain cuida da camada de inteligência do pipeline (retrieval, reranking, montagem de contexto).

**Componentes e responsabilidades:**

| Etapa do pipeline | Componente | Natureza |
|---|---|---|
| Extração de texto (PDFs, DOCX, OCR) | Azure Document Intelligence | Gerenciado |
| Chunking e indexação | Azure AI Search (indexer nativo) | Gerenciado |
| Embeddings | Azure OpenAI (text-embedding-3-small) | Gerenciado |
| Vector store | Azure AI Search (índice vetorial) | Gerenciado |
| Retrieval inicial (top-10) | Azure AI Search (hybrid search) | Gerenciado |
| Reranking (top-10 → top-5) | LangChain + cross-encoder (ex: Cohere Rerank) | Código próprio |
| Montagem de contexto e posicionamento de chunks | LangChain | Código próprio |
| Geração | Azure OpenAI GPT-4o | Gerenciado (ADR-0001) |

**Sobre o conector SharePoint:** O Azure AI Search tem indexer nativo para SharePoint Online — documentos novos são reindexados automaticamente em até 24h, sem código adicional. Cobre ~64% da base documental.

**Sobre o Confluence e planilhas:** Não há indexer nativo Azure para Confluence. Para essas fontes (~36% da base), será necessário um script de extração periódica (Python + API do Confluence) que deposita o conteúdo em blob storage Azure, de onde o AI Search indexa. Planilhas XLSX seguem o mesmo fluxo via Document Intelligence. Isso significa que o "buy" não elimina 100% do código customizado — fato que a decisão inicial subestimava.

---

## Consequências

**Positivas:**
- O managed service cuida das etapas de maior complexidade operacional (extração, OCR, indexação, atualização automática do SharePoint) sem necessidade de MLOps.
- O indexer nativo do SharePoint resolve o requisito de atualização em 24h para ~64% da base sem código adicional.
- OCR via Azure Document Intelligence tem qualidade superior ao Tesseract para tabelas complexas — o tipo de conteúdo predominante na base da NovaTech.
- LangChain na camada de orquestração mantém flexibilidade total para reranking, posicionamento de chunks e montagem de contexto — alinhado com os requisitos da ADR-0002.
- Toda a infraestrutura de dados fica dentro do tenant Azure da NovaTech — mesma decisão de compliance da ADR-0001.
- A separação de responsabilidades (Azure para dados, LangChain para inteligência do pipeline) facilita a substituição de componentes individualmente no futuro.

**Negativas:**
- **Custo recorrente:** Azure AI Search custa ~$250-500/mês — é o maior item de custo operacional do sistema, 20-30x maior que o custo do LLM. Precisa estar explicitamente no orçamento aprovado pela NovaTech.
- **Lock-in na camada de dados:** Migrar o índice do Azure AI Search para outra plataforma no futuro exige reindexação completa da base. O LangChain mitiga o lock-in na camada de orquestração, mas não na camada de dados.
- **Confluence e planilhas exigem código customizado:** 36% da base não tem connector nativo. A economia de tempo do managed service é menor do que parecia inicialmente.
- **LangChain como dependência adicional:** Adiciona uma biblioteca com ciclo de releases acelerado e histórico de breaking changes. Precisa de política de versionamento explícita no projeto.
- **Diagnóstico limitado na camada de indexação:** O chunking e a tokenização internos do Azure AI Search têm visibilidade parcial. Problemas de extração em documentos muito complexos podem ser difíceis de depurar.

---

## Processo de Validação — Devil's Advocate

A decisão inicial desta ADR era pelo buy puro (Opção 2). Após sessão de questionamento crítico, cinco objeções foram levantadas. Duas delas alteraram a decisão; as demais foram incorporadas como consequências negativas explícitas.

**Objeção 1: "Você terceirizou o controle sobre a parte mais crítica."**
Rebatida parcialmente. O Azure AI Search expõe scores e chunks recuperados via API — diagnóstico é possível. A limitação de customização do algoritmo interno é real mas aceitável para v1. Incorporada como consequência negativa ("diagnóstico limitado na camada de indexação").

**Objeção 2: "36% da base ainda exige código customizado — você superestimou a economia de tempo."**
Válida. A decisão inicial apresentava o managed service como eliminando quase todo o código customizado. A revisão reconhece explicitamente que Confluence e planilhas exigem scripts de extração de qualquer forma. Incorporada na seção de decisão e consequências.

**Objeção 3: "O custo do AI Search é 20-30x maior que o LLM e você mal mencionou."**
Válida. O custo recorrente (~$250-500/mês) é o maior item operacional do sistema e foi subestimado na versão inicial. Incorporado como consequência negativa com destaque explícito.

**Objeção 4: "O lock-in é mais sério do que você reconheceu."**
Rebatida com contexto: a NovaTech é Microsoft-first e a probabilidade de migração de cloud nos próximos 3-5 anos é baixa. O lock-in é um trade-off aceitável dado o perfil do cliente. A arquitetura híbrida mitiga parcialmente o lock-in ao manter LangChain na orquestração.

**Objeção 5: "ADR-0002 e ADR-0004 estão em conflito — você decidiu reranker flexível mas escolheu plataforma com reranker rígido."**
Válida e determinante. Esta objeção levou à revisão da decisão de buy puro para arquitetura híbrida. O Azure AI Search permanece na camada de dados; LangChain assume a orquestração de retrieval e reranking, preservando a flexibilidade necessária para o cross-encoder definido na ADR-0002.

---

## Alternativas Consideradas e Descartadas

### Buy puro: Azure AI Search + Azure AI Foundry para toda a orquestração — Descartada

Foi a decisão inicial, revisada após o processo de devil's advocate. O problema central: o reranker nativo do Azure AI Search não oferece flexibilidade para implementar o cross-encoder definido na ADR-0002. Manter o buy puro exigiria ou rever a estratégia de reranking da ADR-0002 (aceitando qualidade inferior de retrieval) ou adicionar um serviço externo de reranking em cima do managed service de qualquer forma — perdendo a simplicidade que justificava a escolha. A arquitetura híbrida resolve o conflito com menos compromisso.

### Build puro: LangChain + ChromaDB/FAISS (open-source, self-hosted) — Descartada

Oferece controle total e custo de infraestrutura potencialmente menor no longo prazo. Descartada por três razões: (1) configurar e operar ChromaDB/FAISS em produção com qualidade consome semanas em um prazo de 3 meses; (2) OCR de tabelas complexas com Tesseract exige tuning que o Azure Document Intelligence entrega sem esforço; (3) o connector nativo do SharePoint — que cobre 64% da base — não tem equivalente open-source de qualidade comparable. A arquitetura híbrida captura os benefícios do managed service exatamente onde ele é mais vantajoso, sem abrir mão da flexibilidade onde ela é necessária.

**Condição de revisão:** Se o volume crescer para centenas de milhares de documentos, se o custo do Azure AI Search se tornar proibitivo, ou se a NovaTech contratar equipe técnica para operar infraestrutura própria, o build puro deve ser reavaliado.
