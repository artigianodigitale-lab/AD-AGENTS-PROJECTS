#!/usr/bin/env python3
"""Sforzo condizionale: quanto modello spendere per un task, deciso prima di spenderlo (`DEC-0145`).

## Il problema che chiude

DeepSeek V4.1 Flash espone quattro livelli di ragionamento, e il fornitore stesso li
descrive così:

    off    «Use for simple tasks that do not need reasoning»
    low    «Prefer for routine or latency-sensitive tasks»
    high   «The default balance for most tasks»   <- il default
    max    «Reserve for the hardest quality-first tasks»

Quattro fasce dichiarate, **un solo valore applicato per inerzia**. Una rinomina di file
parte a `high` esattamente come la diagnosi di un difetto sottile. È la stessa inefficienza
che il mixture-of-experts risolve nei modelli — calcolo condizionale — applicata all'unica
dimensione che resta con un solo provider.

## Perché una tabella e non una regola

Un `if` con un `else: "high"` sarebbe **un default tacito**: la stessa inerzia di prima,
solo scritta in codice. Qui ogni tipo di task ha la sua riga e il suo perché, e un tipo
sconosciuto **non indovina** — esce 1 e dice quali conosce. Se la tabella non copre un tipo,
lo si vede subito invece di scoprirlo dal conto dei token.

## La tabella è un dato

`~/.dsh/sforzo.json` sovrascrive le righe che vuole, senza toccare questo file. Cambiare
quanto spendere su una classe di task non deve essere un rilascio.

## Uso

    python3 tools/sforzo.py scegli quality_verdict     # -> max
    python3 tools/sforzo.py tabella
    python3 tools/sforzo.py copertura                  # la tabella copre i task delle card?
    python3 tools/sforzo.py --json ...

Esiti: **0** trovato · **1** non trovato / copertura incompleta · **2** errore d'uso.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parents[1]
CONFIGURAZIONE = Path.home() / ".dsh" / "sforzo.json"

#: I quattro livelli che il fornitore dichiara. Non se ne inventano altri: un livello che
#: il modello non conosce verrebbe ignorato, e la tabella direbbe una cosa falsa.
LIVELLI = ("off", "low", "high", "max")

MOTIVO_MAX = "sbagliare qui costa caro e non si vede subito"
MOTIVO_OFF = "compito meccanico: si scrive cio' che e' gia' deciso"
MOTIVO_LOW = "serve capire, ma il rischio e' basso e la latenza conta"
MOTIVO_HIGH = "il caso normale: serve ragionamento vero"

#: La tabella predefinita: 96 tipi, uno per ogni `authorized_task_types` del registro card.
#: Generata una volta dalle card e poi **scritta**, non ricalcolata: una tabella che si
#: ricalcola da sola non si puo' correggere riga per riga.
TABELLA: dict[str, tuple[str, str]] = {
    "accessibility_evidence": ("low", MOTIVO_LOW),
    "analytics": ("high", MOTIVO_HIGH),
    "api_contract": ("high", MOTIVO_HIGH),
    "api_implementation": ("high", MOTIVO_HIGH),
    "application_draft": ("high", MOTIVO_HIGH),
    "archetype": ("high", MOTIVO_HIGH),
    "architecture_proposal": ("max", MOTIVO_MAX),
    "assignment": ("off", MOTIVO_OFF),
    "brand_model_selection": ("high", MOTIVO_HIGH),
    "brand_test": ("high", MOTIVO_HIGH),
    "budget": ("low", MOTIVO_LOW),
    "build": ("low", MOTIVO_LOW),
    "build_evidence": ("low", MOTIVO_LOW),
    "build_optimization": ("high", MOTIVO_HIGH),
    "business_assignment": ("high", MOTIVO_HIGH),
    "business_case": ("high", MOTIVO_HIGH),
    "business_escalation": ("max", MOTIVO_MAX),
    "business_logic": ("high", MOTIVO_HIGH),
    "business_model_canvas": ("high", MOTIVO_HIGH),
    "business_review": ("high", MOTIVO_HIGH),
    "campaign_proposal": ("high", MOTIVO_HIGH),
    "cash_flow_scenario": ("high", MOTIVO_HIGH),
    "ci": ("low", MOTIVO_LOW),
    "coaching_framework": ("high", MOTIVO_HIGH),
    "commercial_proposal": ("high", MOTIVO_HIGH),
    "competitor_analysis": ("high", MOTIVO_HIGH),
    "content": ("off", MOTIVO_OFF),
    "contract_checklist": ("low", MOTIVO_LOW),
    "cost_monitoring": ("low", MOTIVO_LOW),
    "crawl_audit": ("low", MOTIVO_LOW),
    "cross_product_coordination": ("max", MOTIVO_MAX),
    "data_pipeline": ("high", MOTIVO_HIGH),
    "design_guidance": ("high", MOTIVO_HIGH),
    "dev_migration": ("high", MOTIVO_HIGH),
    "documentation": ("off", MOTIVO_OFF),
    "domain_analysis": ("high", MOTIVO_HIGH),
    "escalation": ("max", MOTIVO_MAX),
    "finance_domain": ("high", MOTIVO_HIGH),
    "functional_evidence": ("low", MOTIVO_LOW),
    "grant_scan": ("high", MOTIVO_HIGH),
    "growth_experiment": ("high", MOTIVO_HIGH),
    "health_analysis": ("high", MOTIVO_HIGH),
    "hiring_plan": ("high", MOTIVO_HIGH),
    "icp": ("high", MOTIVO_HIGH),
    "identity": ("high", MOTIVO_HIGH),
    "integration": ("high", MOTIVO_HIGH),
    "investment_research": ("high", MOTIVO_HIGH),
    "issue_spotting": ("high", MOTIVO_HIGH),
    "localization": ("low", MOTIVO_LOW),
    "market_structure": ("high", MOTIVO_HIGH),
    "marketing_plan": ("high", MOTIVO_HIGH),
    "methodology_review": ("max", MOTIVO_MAX),
    "migration_proposal": ("high", MOTIVO_HIGH),
    "migration_script": ("low", MOTIVO_LOW),
    "naming_proposal": ("low", MOTIVO_LOW),
    "narrative": ("high", MOTIVO_HIGH),
    "okr": ("low", MOTIVO_LOW),
    "onboarding": ("high", MOTIVO_HIGH),
    "performance_evidence": ("low", MOTIVO_LOW),
    "personas": ("high", MOTIVO_HIGH),
    "pipeline": ("high", MOTIVO_HIGH),
    "policy_proposal": ("high", MOTIVO_HIGH),
    "portfolio_analysis": ("high", MOTIVO_HIGH),
    "positioning": ("high", MOTIVO_HIGH),
    "pricing_analysis": ("high", MOTIVO_HIGH),
    "prioritization": ("high", MOTIVO_HIGH),
    "privacy_review": ("max", MOTIVO_MAX),
    "process_design": ("high", MOTIVO_HIGH),
    "quality_verdict": ("max", MOTIVO_MAX),
    "release_policy": ("max", MOTIVO_MAX),
    "release_preparation": ("high", MOTIVO_HIGH),
    "reporting": ("off", MOTIVO_OFF),
    "requirements": ("high", MOTIVO_HIGH),
    "retention_proposal": ("high", MOTIVO_HIGH),
    "review_evidence": ("low", MOTIVO_LOW),
    "role_definition": ("high", MOTIVO_HIGH),
    "schema_proposal": ("low", MOTIVO_LOW),
    "security_audit": ("max", MOTIVO_MAX),
    "security_evidence": ("low", MOTIVO_LOW),
    "segmentation": ("high", MOTIVO_HIGH),
    "selection_process": ("high", MOTIVO_HIGH),
    "seo": ("high", MOTIVO_HIGH),
    "shared_platform": ("max", MOTIVO_MAX),
    "strategy": ("high", MOTIVO_HIGH),
    "supplier_analysis": ("high", MOTIVO_HIGH),
    "swot": ("high", MOTIVO_HIGH),
    "symbolic_coherence": ("high", MOTIVO_HIGH),
    "tone_of_voice": ("low", MOTIVO_LOW),
    "ui_implementation": ("high", MOTIVO_HIGH),
    "unit_economics": ("high", MOTIVO_HIGH),
    "user_research": ("high", MOTIVO_HIGH),
    "user_story": ("high", MOTIVO_HIGH),
    "ux_evidence": ("low", MOTIVO_LOW),
    "visual_brief": ("high", MOTIVO_HIGH),
    "web_extraction": ("low", MOTIVO_LOW),
    "web_scraping": ("low", MOTIVO_LOW),
}


class ErroreConfigurazione(Exception):
    """La configurazione c'è ma non si legge. Non si ignora in silenzio."""


def leggi_configurazione() -> dict[str, tuple[str, str]]:
    """Le righe sovrascritte dall'utente. Vuoto se il file non c'è.

    Una configurazione illeggibile **non** viene ignorata: si solleva. Ignorarla vorrebbe
    dire applicare la tabella predefinita credendo di applicare la propria — il tipo di
    difetto silenzioso che questo strumento esiste per evitare.
    """
    if not CONFIGURAZIONE.is_file():
        return {}
    try:
        grezzo = json.loads(CONFIGURAZIONE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        raise ErroreConfigurazione(
            f"la configurazione esiste ma non si legge: {CONFIGURAZIONE}\n  {e}") from e
    if not isinstance(grezzo, dict):
        raise ErroreConfigurazione(
            f"la configurazione deve essere un oggetto {{\"tipo\": \"livello\"}}: {CONFIGURAZIONE}")
    fuori = {}
    for tipo, valore in grezzo.items():
        livello = valore if isinstance(valore, str) else None
        if livello not in LIVELLI:
            raise ErroreConfigurazione(
                f"«{tipo}» ha un livello non valido ({valore!r}): ammessi {', '.join(LIVELLI)}")
        fuori[tipo] = (livello, "sovrascritto in ~/.dsh/sforzo.json")
    return fuori


def tabella_effettiva() -> dict[str, tuple[str, str]]:
    """La predefinita, con sopra le righe sovrascritte."""
    effettiva = dict(TABELLA)
    effettiva.update(leggi_configurazione())
    return effettiva


def scegli(tipo: str) -> tuple[str, str] | None:
    """Il livello per un tipo di task, o `None` se la tabella non lo conosce."""
    return tabella_effettiva().get(tipo)


def tipi_delle_card() -> set[str]:
    """I `authorized_task_types` dichiarati nelle card: la verità su quali tipi esistono."""
    tipi: set[str] = set()
    for documento in ("AGENT-CARDS-V2.md", "AGENT-CARDS-BUSINESS.md"):
        percorso = RADICE / documento
        if not percorso.is_file():
            continue
        testo = percorso.read_text(encoding="utf-8", errors="ignore")
        for blocco in re.findall(r"authorized_task_types:\s*\[([^\]]*)\]", testo):
            for voce in blocco.split(","):
                voce = voce.strip().strip("\"'")
                if voce:
                    tipi.add(voce)
    return tipi


def copertura() -> tuple[set[str], set[str]]:
    """(tipi delle card scoperti dalla tabella, tipi della tabella che le card non hanno)."""
    card = tipi_delle_card()
    miei = set(tabella_effettiva())
    return card - miei, miei - card


# ----------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    analizzatore = argparse.ArgumentParser(
        description="Quanto modello spendere per un task, deciso prima di spenderlo (DEC-0145).",
        epilog="Esiti: 0 trovato · 1 non trovato · 2 errore d'uso.",
    )
    sotto = analizzatore.add_subparsers(dest="comando", required=True)

    p_scegli = sotto.add_parser("scegli", help="il livello per un tipo di task")
    p_scegli.add_argument("tipo")
    p_scegli.add_argument("--json", action="store_true")

    sotto.add_parser("tabella", help="la mappa completa, con il perche'")
    sotto.add_parser("copertura", help="la tabella copre i task type delle card?")

    argomenti = analizzatore.parse_args(argv)

    try:
        if argomenti.comando == "scegli":
            scelta = scegli(argomenti.tipo)
            if scelta is None:
                conosciuti = sorted(tabella_effettiva())
                if argomenti.json:
                    print(json.dumps({"trovato": False, "conosciuti": conosciuti},
                                     ensure_ascii=False))
                else:
                    print(f"  tipo sconosciuto: «{argomenti.tipo}»", file=sys.stderr)
                    print(f"  la tabella conosce {len(conosciuti)} tipi. "
                          "Un default tacito sarebbe peggio di un errore: aggiungi la riga.",
                          file=sys.stderr)
                return 1
            livello, perche = scelta
            if argomenti.json:
                print(json.dumps({"trovato": True, "tipo": argomenti.tipo,
                                  "livello": livello, "perche": perche}, ensure_ascii=False))
            else:
                print(livello)
            return 0

        if argomenti.comando == "tabella":
            effettiva = tabella_effettiva()
            for livello in LIVELLI:
                righe = sorted((t, p) for t, (l, p) in effettiva.items() if l == livello)
                print(f"\n  {livello.upper()}  ({len(righe)} tipi)")
                for tipo, perche in righe:
                    print(f"    {tipo:34} {perche}")
            return 0

        if argomenti.comando == "copertura":
            mancanti, orfani = copertura()
            print(f"  tipi delle card:    {len(tipi_delle_card())}")
            print(f"  tipi nella tabella: {len(tabella_effettiva())}")
            if mancanti:
                print(f"\n  SCOPERTI ({len(mancanti)}) — le card li autorizzano, la tabella no:")
                for t in sorted(mancanti):
                    print(f"    {t}")
            if orfani:
                print(f"\n  senza card ({len(orfani)}) — la tabella li ha, le card no:")
                for t in sorted(orfani):
                    print(f"    {t}")
            if not mancanti:
                print("\n  la tabella copre tutti i task type delle card")
                return 0
            return 1

    except ErroreConfigurazione as e:
        print(f"  ERRORE: {e}", file=sys.stderr)
        return 2

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
