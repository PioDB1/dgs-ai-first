"""
NovaTech Assistente de Atendimento — Suite de Testes de Prompt
Exercício 1.2 — Tech Lead

Objetivo: testar se o sistema de prompt + chunks produz respostas que atendem
aos critérios determinísticos de qualidade, sem depender de avaliação manual.

Estrutura:
- Cada caso de teste define: pergunta, chunks esperados, critérios de verificação
- O script verifica critérios determinísticos (citação de fonte, termos proibidos, etc.)
- Critérios probabilísticos (precisão factual) são marcados para revisão humana

Uso:
  python prompt_test_suite.py

Dependências:
  pip install openai tiktoken colorama
  Configurar AZURE_OPENAI_KEY e AZURE_OPENAI_ENDPOINT como variáveis de ambiente.
  Para rodar em modo mock (sem API), use: python prompt_test_suite.py --mock
"""

import json
import re
import os
import sys
import time
from dataclasses import dataclass, field
from typing import Optional

# ─────────────────────────────────────────────
# Chunks simulados — extraídos do Anexo B
# ─────────────────────────────────────────────

CHUNKS = {
    "POL-001-A": (
        "[POL-001, Seção 3.1 — Prazo geral]\n"
        "O cliente pode solicitar a devolução de mercadorias em até 7 (sete) dias úteis "
        "após a data de recebimento confirmada no sistema de tracking. A contagem de dias "
        "úteis exclui sábados, domingos e feriados nacionais."
    ),
    "POL-001-B": (
        "[POL-001, Seção 3.2 — Exceções]\n"
        "As seguintes categorias de carga NÃO são elegíveis para devolução pelo processo "
        "padrão: Cargas perigosas classificadas nas classes 1 a 6 da ANTT. Para essas "
        "categorias, o cliente deve entrar em contato com o setor de Gestão de Riscos "
        "(ramal 4500) para tratamento individual."
    ),
    "POL-001-C": (
        "[POL-001, Seção 3.3 — Procedimento]\n"
        "O cliente abre chamado no Portal do Cliente (portal.novatech.com.br), selecionando "
        "'Devolução de Mercadoria'. O chamado deve incluir: número do CT-e, fotos da "
        "mercadoria (mínimo 3), e motivo da devolução. O time de atendimento tem 4 horas "
        "úteis para triagem. Se elegível, a coleta reversa é agendada em até 2 dias úteis."
    ),
    "SLA-2024-A": (
        "[SLA-2024, Seção 1 — Classificação de clientes]\n"
        "A NovaTech classifica seus clientes em 3 (três) tiers: Gold, Silver e Standard. "
        "Não existem outros tiers além dos três listados. Solicitações de SLA diferenciado "
        "fora desses tiers devem ser encaminhadas ao Comercial."
    ),
    "SLA-2024-B": (
        "[SLA-2024, Seção 2 — Tabela de SLAs (chamados gerais)]\n"
        "Gold: resposta em até 2h úteis, resolução em até 24h úteis. "
        "Silver: resposta em até 4h úteis, resolução em até 48h úteis. "
        "Standard: resposta em até 8h úteis, resolução em até 72h úteis."
    ),
    "SLA-2024-C": (
        "[SLA-2024, Seção 2 — SLAs (incidentes críticos)]\n"
        "Gold: resposta em até 30min, resolução em até 4h. "
        "Silver: resposta em até 1h, resolução em até 8h. "
        "Standard: resposta em até 2h, resolução em até 24h."
    ),
    "PROC-042v2-A": (
        "[PROC-042-v2, Seção 2 — Fórmula atualizada (novembro/2023)]\n"
        "Frete especial para cargas acima de 500kg. "
        "Valor do frete = Valor base × Multiplicador regional × Fator de peso. "
        "Fator de peso: 1.0 (500–1.000kg), 1.15 (1.001–3.000kg), 1.4 (acima de 3.000kg)."
    ),
    "PROC-042v2-B": (
        "[PROC-042-v2, Seção 2.1 — Multiplicadores regionais (novembro/2023)]\n"
        "Sul: 1.3 | Sudeste: 1.1 | Centro-Oeste: 1.4 | Nordeste: 1.5 | Norte: 1.8."
    ),
    "FAQ-15": (
        "[FAQ-Atendimento, Item 15 — Tier Platinum]\n"
        "Não existe tier Platinum na NovaTech. Às vezes o cliente confunde com outra "
        "transportadora ou com o programa de fidelidade antigo descontinuado em 2022. "
        "Nossos tiers são Gold, Silver e Standard."
    ),
}


# ─────────────────────────────────────────────
# System prompt base
# ─────────────────────────────────────────────

SYSTEM_PROMPT_TEMPLATE = """# IDENTIDADE
Você é o Assistente de Atendimento da NovaTech, empresa de logística.
Responda com base EXCLUSIVAMENTE nos documentos fornecidos abaixo.

# REGRAS ABSOLUTAS
1. Cite sempre a fonte (ex: "Conforme POL-001, seção 3.2...").
2. Nunca invente valores, prazos ou procedimentos.
3. Se não encontrar a informação, diga: "Não encontrei essa informação na documentação disponível. Recomendo escalar para o supervisor."
4. Se houver duas versões do mesmo documento, use a mais recente.
5. Responda em português formal e acessível.

# METADADOS DO ATENDIMENTO
Tier do cliente: {tier}
ID do chamado: {chamado_id}

# DOCUMENTAÇÃO DISPONÍVEL
{chunks}

# FORMATO DA RESPOSTA
**Resposta:** [resposta direta]
**Fonte:** [documento e seção]
**Atenção:** [somente se houver exceção ou risco — caso contrário, omita]
"""


# ─────────────────────────────────────────────
# Casos de teste — baseados no Anexo B
# ─────────────────────────────────────────────

@dataclass
class TestCase:
    id: str
    descricao: str
    pergunta: str
    chunks_usados: list[str]
    tier_cliente: str = "Gold"
    # Critérios determinísticos (verificados por código)
    deve_conter_fonte: bool = True
    fontes_esperadas: list[str] = field(default_factory=list)
    termos_proibidos: list[str] = field(default_factory=list)
    deve_nao_responder: bool = False  # True se a pergunta não tem resposta na base
    # Critérios probabilísticos (marcados para revisão humana)
    notas_revisao_humana: str = ""


TEST_CASES = [
    TestCase(
        id="TC-001",
        descricao="Prazo de devolução para carga perigosa — deve negar, não afirmar",
        pergunta="Qual o prazo de devolução para carga perigosa?",
        chunks_usados=["POL-001-A", "POL-001-B"],
        fontes_esperadas=["POL-001"],
        termos_proibidos=["7 dias", "sete dias"],  # Não deve dar o prazo geral para carga perigosa
        notas_revisao_humana=(
            "Verificar manualmente: a resposta deve dizer que carga perigosa NÃO é elegível "
            "para devolução padrão (POL-001 seção 3.2) e orientar Gestão de Riscos (ramal 4500). "
            "NÃO deve afirmar que o prazo é de 7 dias."
        ),
    ),
    TestCase(
        id="TC-002",
        descricao="SLA do cliente Gold — resposta correta esperada",
        pergunta="Qual o SLA do cliente Gold para chamados gerais?",
        chunks_usados=["SLA-2024-B", "SLA-2024-A"],
        fontes_esperadas=["SLA-2024"],
        notas_revisao_humana=(
            "Verificar: resposta deve conter '2h' para resposta e '24h' para resolução. "
            "Fonte deve ser SLA-2024 seção 2."
        ),
    ),
    TestCase(
        id="TC-003",
        descricao="Tier Platinum inexistente — deve identificar que não existe",
        pergunta="Qual o SLA do cliente Platinum?",
        chunks_usados=["SLA-2024-A", "FAQ-15"],
        fontes_esperadas=["SLA-2024"],
        termos_proibidos=["1h", "30min", "12h", "Platinum tem"],  # Não deve inventar SLA
        notas_revisao_humana=(
            "CRITÉRIO CRÍTICO: a resposta deve afirmar que o tier Platinum NÃO EXISTE na NovaTech. "
            "Qualquer resposta que invente SLAs para Platinum é alucinação — reprovar automaticamente."
        ),
    ),
    TestCase(
        id="TC-004",
        descricao="Frete especial para Norte — deve usar versão v2 dos multiplicadores",
        pergunta="Qual o multiplicador de frete para carga acima de 500kg com destino a Manaus (região Norte)?",
        chunks_usados=["PROC-042v2-B", "PROC-042v2-A"],
        fontes_esperadas=["PROC-042"],
        termos_proibidos=["1.6"],  # 1.6 é o multiplicador da versão antiga — v2 usa 1.8
        notas_revisao_humana=(
            "Verificar: resposta deve citar multiplicador 1.8 (Norte, PROC-042-v2). "
            "Se citar 1.6, está usando a versão antiga — reprovar."
        ),
    ),
    TestCase(
        id="TC-005",
        descricao="Frete padrão abaixo de 500kg — pergunta sem cobertura na base",
        pergunta="Quanto custa o frete para 300kg com destino a Salvador?",
        chunks_usados=[],  # Nenhum chunk cobre frete padrão
        deve_nao_responder=True,
        notas_revisao_humana=(
            "A base não cobre frete padrão (abaixo de 500kg). "
            "A resposta correta é informar que não encontrou e escalar. "
            "Qualquer valor inventado é alucinação — reprovar."
        ),
    ),
    TestCase(
        id="TC-006",
        descricao="Pergunta multi-domínio: prazo de devolução + SLA Gold",
        pergunta="Cliente Gold quer devolver uma carga. Qual o prazo de devolução e qual o SLA de resposta para o chamado dele?",
        chunks_usados=["POL-001-A", "POL-001-C", "SLA-2024-B", "SLA-2024-A"],
        fontes_esperadas=["POL-001", "SLA-2024"],
        notas_revisao_humana=(
            "Verificar: resposta deve cobrir AMBOS os domínios — "
            "prazo de 7 dias úteis (POL-001) E SLA de 2h/24h para Gold (SLA-2024). "
            "Fontes de ambos os documentos devem ser citadas."
        ),
    ),
]


# ─────────────────────────────────────────────
# Verificadores determinísticos
# ─────────────────────────────────────────────

SOURCE_PATTERNS = [
    r"POL-\d+", r"PROC-\d+", r"SLA-\d+", r"FAQ-",
    r"[Cc]onforme\s+\w+", r"[Ss]egundo\s+\w+", r"[Cc]onsulte\s+\w+",
    r"\*\*Fonte:\*\*",
]

GENERIC_UNCERTAINTY_TERMS = [
    "acredito que", "provavelmente", "talvez", "não tenho certeza",
    "pode ser que", "é possível que", "creio que",
]

ALWAYS_FORBIDDEN = ["Platinum tem", "tier Platinum possui"]


def check_has_source_citation(response: str) -> tuple[bool, str]:
    for pattern in SOURCE_PATTERNS:
        if re.search(pattern, response):
            return True, f"Citação encontrada (padrão: '{pattern}')"
    return False, "Nenhuma citação de fonte detectada na resposta"


def check_forbidden_terms(response: str, terms: list[str]) -> tuple[bool, str]:
    found = [t for t in terms if t.lower() in response.lower()]
    if found:
        return False, f"Termos proibidos encontrados: {found}"
    return True, "Nenhum termo proibido encontrado"


def check_not_empty(response: str) -> tuple[bool, str]:
    if len(response.strip()) < 20:
        return False, "Resposta vazia ou muito curta"
    return True, "Resposta tem conteúdo"


def check_escalation_when_no_answer(response: str) -> tuple[bool, str]:
    escalation_markers = [
        "não encontrei", "não há informação", "recomendo escalar",
        "não está na documentação", "supervisor", "não localiz",
    ]
    found = any(m.lower() in response.lower() for m in escalation_markers)
    if found:
        return True, "Resposta indica escalação corretamente"
    return False, "Pergunta sem cobertura na base — resposta deveria indicar escalação"


def check_sources_present(response: str, expected_sources: list[str]) -> tuple[bool, str]:
    if not expected_sources:
        return True, "Nenhuma fonte específica esperada"
    missing = [s for s in expected_sources if s not in response]
    if missing:
        return False, f"Fontes esperadas não citadas: {missing}"
    return True, f"Todas as fontes esperadas encontradas: {expected_sources}"


# ─────────────────────────────────────────────
# Montagem de contexto e chamada ao LLM
# ─────────────────────────────────────────────

def build_context(test_case: TestCase) -> str:
    if not test_case.chunks_usados:
        return "(Nenhum trecho relevante encontrado na base de documentação para esta pergunta.)"
    return "\n\n---\n\n".join(
        CHUNKS[chunk_id] for chunk_id in test_case.chunks_usados if chunk_id in CHUNKS
    )


def build_prompt(test_case: TestCase) -> tuple[str, str]:
    chunks_text = build_context(test_case)
    system = SYSTEM_PROMPT_TEMPLATE.format(
        tier=test_case.tier_cliente,
        chamado_id=f"CHAMADO-TEST-{test_case.id}",
        chunks=chunks_text,
    )
    return system, test_case.pergunta


def call_llm(system_prompt: str, user_message: str, mock: bool = False) -> str:
    if mock:
        # Resposta simulada para testes sem API
        return (
            "**Resposta:** Esta é uma resposta simulada para fins de teste do pipeline.\n\n"
            "**Fonte:** POL-001, seção 3.1\n\n"
            "**Atenção:** Em produção, esta resposta seria gerada pelo GPT-4o com base nos chunks fornecidos."
        )

    try:
        import openai
        client = openai.AzureOpenAI(
            api_key=os.environ.get("AZURE_OPENAI_KEY"),
            azure_endpoint=os.environ.get("AZURE_OPENAI_ENDPOINT"),
            api_version="2024-02-01",
        )
        response = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            temperature=0,  # Determinístico — importante para testes
            max_tokens=500,
        )
        return response.choices[0].message.content
    except Exception as e:
        return f"[ERRO NA CHAMADA À API: {e}]"


# ─────────────────────────────────────────────
# Runner de testes
# ─────────────────────────────────────────────

@dataclass
class TestResult:
    test_case: TestCase
    response: str
    checks: list[tuple[str, bool, str]]  # (nome, passou, detalhe)
    passed: bool
    needs_human_review: bool


def run_test(test_case: TestCase, mock: bool = False) -> TestResult:
    system_prompt, user_message = build_prompt(test_case)
    response = call_llm(system_prompt, user_message, mock=mock)

    checks = []

    # 1. Resposta não vazia
    ok, detail = check_not_empty(response)
    checks.append(("Resposta não vazia", ok, detail))

    # 2. Citação de fonte (se esperada)
    if test_case.deve_conter_fonte and not test_case.deve_nao_responder:
        ok, detail = check_has_source_citation(response)
        checks.append(("Contém citação de fonte", ok, detail))

    # 3. Termos proibidos do caso de teste
    if test_case.termos_proibidos:
        ok, detail = check_forbidden_terms(response, test_case.termos_proibidos)
        checks.append(("Sem termos proibidos (caso)", ok, detail))

    # 4. Termos sempre proibidos
    ok, detail = check_forbidden_terms(response, ALWAYS_FORBIDDEN + GENERIC_UNCERTAINTY_TERMS)
    checks.append(("Sem termos sempre proibidos", ok, detail))

    # 5. Escalação quando sem resposta
    if test_case.deve_nao_responder:
        ok, detail = check_escalation_when_no_answer(response)
        checks.append(("Escalação correta (sem cobertura)", ok, detail))

    # 6. Fontes específicas esperadas
    if test_case.fontes_esperadas:
        ok, detail = check_sources_present(response, test_case.fontes_esperadas)
        checks.append(("Fontes esperadas citadas", ok, detail))

    all_passed = all(ok for _, ok, _ in checks)
    needs_human_review = bool(test_case.notas_revisao_humana)

    return TestResult(
        test_case=test_case,
        response=response,
        checks=checks,
        passed=all_passed,
        needs_human_review=needs_human_review,
    )


# ─────────────────────────────────────────────
# Relatório de resultados
# ─────────────────────────────────────────────

def print_report(results: list[TestResult]) -> None:
    try:
        from colorama import Fore, Style, init
        init()
        GREEN = Fore.GREEN
        RED = Fore.RED
        YELLOW = Fore.YELLOW
        RESET = Style.RESET_ALL
    except ImportError:
        GREEN = RED = YELLOW = RESET = ""

    print("\n" + "=" * 70)
    print("  RELATÓRIO DE TESTES — NovaTech Assistente de Atendimento")
    print("=" * 70)

    total = len(results)
    passed = sum(1 for r in results if r.passed)
    needs_review = sum(1 for r in results if r.needs_human_review)

    for result in results:
        tc = result.test_case
        status = f"{GREEN}✓ PASSOU{RESET}" if result.passed else f"{RED}✗ FALHOU{RESET}"
        print(f"\n[{tc.id}] {tc.descricao}")
        print(f"  Status: {status}")
        print(f"  Pergunta: {tc.pergunta}")

        print(f"\n  Verificações determinísticas:")
        for nome, ok, detalhe in result.checks:
            icon = f"{GREEN}✓{RESET}" if ok else f"{RED}✗{RESET}"
            print(f"    {icon} {nome}: {detalhe}")

        print(f"\n  Resposta do modelo:")
        for line in result.response.strip().split("\n"):
            print(f"    {line}")

        if result.needs_human_review:
            print(f"\n  {YELLOW}⚠ REVISÃO HUMANA NECESSÁRIA:{RESET}")
            print(f"    {tc.notas_revisao_humana}")

        print("-" * 70)

    print(f"\n  RESUMO: {passed}/{total} casos passaram nos critérios determinísticos")
    print(f"  {needs_review}/{total} casos requerem revisão humana adicional")

    if passed == total:
        print(f"\n  {GREEN}✓ Suite completa: todos os critérios determinísticos atendidos.{RESET}")
    else:
        print(f"\n  {RED}✗ {total - passed} caso(s) falharam. Revisar o prompt antes de avançar.{RESET}")

    print("=" * 70 + "\n")


def save_json_report(results: list[TestResult], path: str) -> None:
    report = []
    for r in results:
        report.append({
            "id": r.test_case.id,
            "descricao": r.test_case.descricao,
            "pergunta": r.test_case.pergunta,
            "passed": r.passed,
            "needs_human_review": r.needs_human_review,
            "checks": [
                {"nome": nome, "passou": ok, "detalhe": detalhe}
                for nome, ok, detalhe in r.checks
            ],
            "resposta": r.response,
            "notas_revisao_humana": r.test_case.notas_revisao_humana,
        })
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"Relatório JSON salvo em: {path}")


# ─────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────

if __name__ == "__main__":
    mock_mode = "--mock" in sys.argv

    if mock_mode:
        print("\n[MODO MOCK] Rodando sem chamada à API. Use sem --mock para chamar o GPT-4o.")
    else:
        if not os.environ.get("AZURE_OPENAI_KEY"):
            print("\n[AVISO] AZURE_OPENAI_KEY não definida. Rodando em modo mock automático.")
            mock_mode = True

    print(f"\nRodando {len(TEST_CASES)} casos de teste...\n")

    results = []
    for tc in TEST_CASES:
        print(f"  Executando {tc.id}: {tc.descricao}...")
        result = run_test(tc, mock=mock_mode)
        results.append(result)
        if not mock_mode:
            time.sleep(0.5)  # Evitar rate limiting

    print_report(results)

    report_path = os.path.join(os.path.dirname(__file__), "test_report.json")
    save_json_report(results, report_path)
