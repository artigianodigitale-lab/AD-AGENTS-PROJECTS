#!/usr/bin/env python3
"""Il linter delle skill: la forma che Agent Skills chiede, verificata senza modello.

    python3 tools/skill_lint.py check [--cartella P] [--json]

Perche' esiste. Una skill e' il pezzo che si carica a chiamata e che decide se l'agente
sa cosa fare. La guida Agent Skills chiede un frontmatter con `name` e `description`,
un SKILL.md sotto le 500 righe e sotto i 5.000 token, e sezioni leggibili (`##`).
Nessuno lo verificava: una skill poteva crescere, perdere la descrizione o chiamarsi
diversamente dalla cartella senza che nessuno se ne accorgesse.

Cosa controlla (violazioni bloccanti):
  - una cartella di skill senza SKILL.md
  - frontmatter assente o non chiuso
  - `name` mancante o diverso dal nome della cartella
  - `description` mancante, vuota, o fuori da 40..1024 caratteri
  - piu' di 500 righe, o piu' di 5.000 token stimati (byte / 4)
  - nessuna intestazione `##`
  - nomi duplicati
Avviso non bloccante: `whenToUse` mancante.

Non giudica se la skill e' buona: controlla la forma, non le prestazioni. L'eval
comportamentale (con modello e baseline) e' un'altra cosa.

Uscita:
    0  nessuna violazione
    1  almeno una violazione
    2  argomento sbagliato
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parents[1]
CARTELLA_SKILL = RADICE / ".brain" / "skills"

MAX_RIGHE = 500
MAX_TOKEN = 5000
MIN_DESCRIZIONE = 40
MAX_DESCRIZIONE = 1024


def _frontmatter(testo: str) -> tuple[dict[str, str] | None, str]:
    righe = testo.splitlines()
    if not righe or righe[0].strip() != "---":
        return None, testo
    for indice in range(1, len(righe)):
        if righe[indice].strip() == "---":
            dati: dict[str, str] = {}
            chiave: str | None = None
            pezzi: list[str] = []

            def chiudi() -> None:
                nonlocal chiave, pezzi
                if chiave is not None:
                    dati[chiave] = " ".join(s.strip() for s in pezzi if s.strip()).strip()
                chiave, pezzi = None, []

            for riga in righe[1:indice]:
                if riga and not riga[0].isspace() and ":" in riga:
                    chiudi()
                    nome, valore = riga.split(":", 1)
                    chiave = nome.strip()
                    valore = valore.strip()
                    if valore in (">", "|", ">-", "|-", ">+", "|+"):
                        valore = ""
                    pezzi = [valore] if valore else []
                elif chiave is not None and riga.strip():
                    pezzi.append(riga)
            chiudi()
            corpo = "\n".join(righe[indice + 1 :])
            return dati, corpo
    return None, testo


def _pulito(valore: str) -> str:
    return valore.strip().strip("\"'")


def controlla_skill(cartella: Path) -> tuple[dict, list[str], list[str]]:
    problemi: list[str] = []
    avvisi: list[str] = []
    percorso = cartella / "SKILL.md"
    if not percorso.is_file():
        scheda = {
            "nome": cartella.name,
            "cartella": cartella.name,
            "righe": 0,
            "byte": 0,
            "token_stimati": 0,
            "description_caratteri": 0,
            "whenToUse": False,
        }
        return scheda, [f"{cartella.name}: manca SKILL.md"], avvisi

    testo = percorso.read_text(encoding="utf-8", errors="replace")
    byte = len(testo.encode("utf-8"))
    righe = len(testo.splitlines())
    token = byte // 4

    dati, _corpo = _frontmatter(testo)
    if dati is None:
        problemi.append(f"{cartella.name}: frontmatter assente o non chiuso (serve --- ... ---)")
        dati = {}

    nome = _pulito(dati.get("name", ""))
    descrizione = _pulito(dati.get("description", ""))

    if not nome:
        problemi.append(f"{cartella.name}: manca name nel frontmatter")
    elif nome != cartella.name:
        problemi.append(f"{cartella.name}: name '{nome}' diverso dalla cartella")
    if not descrizione:
        problemi.append(f"{cartella.name}: manca description nel frontmatter")
    elif not (MIN_DESCRIZIONE <= len(descrizione) <= MAX_DESCRIZIONE):
        problemi.append(
            f"{cartella.name}: description lunga {len(descrizione)} caratteri "
            f"(ammessa {MIN_DESCRIZIONE}..{MAX_DESCRIZIONE})"
        )
    if righe > MAX_RIGHE:
        problemi.append(f"{cartella.name}: {righe} righe (max {MAX_RIGHE})")
    if token > MAX_TOKEN:
        problemi.append(f"{cartella.name}: ~{token} token stimati (max {MAX_TOKEN})")
    if not re.search(r"(?m)^##\s+\S", testo):
        problemi.append(f"{cartella.name}: nessuna intestazione ##")
    if "whenToUse" not in dati:
        avvisi.append(f"{cartella.name}: senza whenToUse (consigliato)")

    scheda = {
        "nome": nome or cartella.name,
        "cartella": cartella.name,
        "righe": righe,
        "byte": byte,
        "token_stimati": token,
        "description_caratteri": len(descrizione),
        "whenToUse": "whenToUse" in dati,
    }
    return scheda, problemi, avvisi


def controlla(radice: Path) -> dict:
    if not radice.is_dir():
        return {
            "schema": 1,
            "skill": [],
            "violazioni": [f"cartella delle skill assente: {radice}"],
            "avvisi": [],
            "esito": "ROSSO",
        }
    schede: list[dict] = []
    violazioni: list[str] = []
    avvisi: list[str] = []
    for sotto in sorted(
        p for p in radice.iterdir() if p.is_dir() and not p.name.startswith(".")
    ):
        scheda, problemi, ammonimenti = controlla_skill(sotto)
        schede.append(scheda)
        violazioni.extend(problemi)
        avvisi.extend(ammonimenti)
    nomi = [s["nome"] for s in schede]
    for nome in sorted({n for n in nomi if nomi.count(n) > 1}):
        violazioni.append(f"nome duplicato: {nome}")
    return {
        "schema": 1,
        "skill": schede,
        "violazioni": violazioni,
        "avvisi": avvisi,
        "esito": "VERDE" if not violazioni else "ROSSO",
    }


def main(argv: list[str] | None = None) -> int:
    argomenti = argv if argv is not None else sys.argv[1:]
    parser = argparse.ArgumentParser(prog="skill_lint.py", description="Il linter delle skill")
    sotto = parser.add_subparsers(dest="comando", required=True)
    check_cmd = sotto.add_parser("check", help="controlla le skill")
    check_cmd.add_argument("--cartella", default=str(CARTELLA_SKILL), help="cartella delle skill")
    check_cmd.add_argument("--json", action="store_true", help="uscita JSON")
    try:
        args = parser.parse_args(argomenti)
    except SystemExit as uscita:
        return int(uscita.code) if isinstance(uscita.code, int) else 2

    if args.comando != "check":
        print(f"skill_lint: comando sconosciuto: {args.comando}", file=sys.stderr)
        return 2

    risultato = controlla(Path(args.cartella))
    if args.json:
        print(json.dumps(risultato, ensure_ascii=False, indent=2))
        return 0 if risultato["esito"] == "VERDE" else 1

    for scheda in risultato["skill"]:
        stato = "ok" if not any(
            v.startswith(scheda["cartella"] + ":") for v in risultato["violazioni"]
        ) else "KO"
        print(
            f"{stato:3} {scheda['cartella']:22} {scheda['righe']:4} righe  "
            f"~{scheda['token_stimati']:5} token  descrizione {scheda['description_caratteri']:4} car."
        )
    for violazione in risultato["violazioni"]:
        print(f"VIOLAZIONE  {violazione}")
    for avviso in risultato["avvisi"]:
        print(f"avviso      {avviso}")
    print()
    if risultato["esito"] == "VERDE":
        print(f"esito: VERDE ({len(risultato['skill'])} skill, 0 violazioni)")
        return 0
    print(
        f"esito: ROSSO ({len(risultato['violazioni'])} violazioni su "
        f"{len(risultato['skill'])} skill)"
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
