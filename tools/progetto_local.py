#!/usr/bin/env python3
"""Genera la meta' generata di `AGENTS.local.md` di un progetto (`DEC-0149`).

## Perche' esiste

DSH carica `AGENTS.md` e `CLAUDE.md` da ogni cartella fra la radice del progetto e la sessione,
e in piu' gli overlay `AGENTS.local.md`. Quel file e' il posto giusto per le regole che valgono
**solo** in un progetto: i testi del sito 12 si cambiano dal banco e non nel codice, i codici
ATECO sono quattro, tre regole di brand con i contrasti misurati.

Ma meta' di quel file e' **stato**, non racconto: quali contratti sono attivi, quali decisioni
riguardano il progetto, quali cicatrici ha. Scritta a mano invecchia in silenzio — e' successo a
`stato.md`, che raccontava una macchina che non esisteva piu'.

Quindi: la parte sopra i marcatori la scrive una persona, la parte sotto la genera questo
comando. La convenzione dei marcatori e' quella di `blueprint.py`, non una seconda.

## Cosa NON fa

Non decide quali regole vanno in un progetto: quella e' una scelta, non una generazione. E non
distingue «vecchio» da «manomesso»: senza un sigillo sul contenuto la distinzione non si puo'
fare, e inventarla sarebbe peggio che dichiararne l'assenza.

## Uso

    python3 tools/progetto_local.py render "12. Alfa Uno"
    python3 tools/progetto_local.py check  "12. Alfa Uno"

Esiti: **0** aggiornato / scritto · **1** indietro · **2** errore.
"""

from __future__ import annotations

import datetime
import re
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parents[1]
PROGETTI = Path.home() / "Progetti"
NOME = "AGENTS.local.md"

#: La stessa convenzione di `blueprint.py`: una sola nel motore.
INIZIO = "<!-- generato:inizio -->"
FINE = "<!-- generato:fine -->"

VERDETTI = ("aggiornato", "indietro", "assente", "senza-marcatori")

TESTA_MINIMA = """# Regole di questo progetto — {progetto}

> Valgono **solo qui**, in aggiunta alla costituzione del motore. Il criterio: se una regola
> vale per tutti i progetti sta nella costituzione, non qui.
>
> **Scrivi qui sopra la riga di sotto.** Ogni regola deve avere la sua fonte (una `DEC-`, un
> `DAC-`, un documento del progetto): una regola senza fonte e' un'opinione con la data sopra.
> La parte sotto i marcatori e' generata dai registri e viene riscritta: non modificarla a mano.

## Il progetto

*Scrivi cosa e' questo progetto, per chi, e cosa non si deve sbagliare qui.*

## Le regole

*Le regole che valgono solo in questo progetto, ognuna con la sua fonte.*

## Cosa non fare

*Gli errori che qui sono gia' stati pagati, o le cose che sembrano ovvie e sono sbagliate.*

---
"""


class ErroreProgetto(Exception):
    """Il progetto non esiste, o non si legge. Si dichiara."""


def _cartella(progetto: str) -> Path:
    """La cartella del progetto: un percorso, o un nome sotto `~/progetti`."""
    candidato = Path(progetto)
    if not candidato.is_absolute():
        candidato = PROGETTI / progetto
    if not candidato.is_dir():
        raise ErroreProgetto(f"il progetto «{progetto}» non esiste: {candidato}")
    return candidato


def _contratti(cartella: Path) -> list[dict]:
    """I contratti del progetto, con stato. Legge da `governance/`, che e' dove vivono."""
    fuori: list[dict] = []
    base = cartella / "governance" / "contratti"
    if not base.is_dir():
        return fuori
    for percorso in sorted(base.rglob("*.yaml")):
        if percorso.name.startswith("_"):
            continue
        testo = percorso.read_text(encoding="utf-8", errors="ignore")
        stato = (re.search(r"^status:\s*(\S+)", testo, re.M) or [None, ""])[1]
        titolo = (re.search(r'^title:\s*"?([^"\n]+)"?', testo, re.M) or [None, ""])[1]
        fuori.append({
            "id": percorso.stem,
            "stato": stato.strip(),
            "titolo": titolo.strip() or "(senza titolo)",
        })
    return fuori


def _prefissi(contratti: list[dict]) -> set[str]:
    """I prefissi degli id del progetto (`DAC`, `NLT`…), **solo quelli prevalenti**.

    Non tutti: un incarico della macchina che capita nel registro del progetto (un `ENG-…`
    che scrive solo li') aggiungerebbe un prefisso che non e' del progetto — e siccome `ENG-`
    compare in mezzo registro delle decisioni, il blocco si riempirebbe di decisioni che col
    progetto non c'entrano. Misurato l'11 dicembre 2026: 5 KB diventati 7,5.

    Si tiene il prefisso piu' frequente. A parita', si tengono tutti: meglio una riga di
    troppo che un progetto senza decisioni.
    """
    conteggio: dict[str, int] = {}
    for contratto in contratti:
        pezzi = contratto["id"].split("-")
        if len(pezzi) >= 2 and pezzi[0]:
            conteggio[pezzi[0]] = conteggio.get(pezzi[0], 0) + 1
    if not conteggio:
        return set()
    massimo = max(conteggio.values())
    return {prefisso for prefisso, quanti in conteggio.items() if quanti == massimo}


def _id_corto(stem: str, quante_parti: int = 2) -> str:
    """`DEC-0146-banco-...` -> `DEC-0146`; `ERR-0110-un-...` -> `ERR-0110`."""
    return "-".join(stem.split("-")[:quante_parti])


def _decisioni(prefissi: set[str], nome: str, massimo: int = 8) -> list[dict]:
    """Le decisioni che riguardano il progetto, **prima quelle che lo hanno nel titolo**.

    Non basta che lo nominino: `DECISIONI/` e' pieno di decisioni del motore che citano un
    progetto di passaggio. Alfa, che e' stato il pilota, compariva in 16 decisioni quasi
    tutte sue solo come contesto.

    Il titolo e' l'argomento. Si mostrano prima quelle col progetto nel titolo, poi le altre,
    e al massimo `massimo`: un elenco senza tetto smette di essere letto.
    """
    fuori: list[dict] = []
    cartella = RADICE / "DECISIONI"
    if not cartella.is_dir():
        return fuori
    cerca = [f"{p}-" for p in sorted(prefissi)] + [nome]
    #: Il nome **senza il numero**: un titolo dice «Alfa», non «1. Alfa». Serve solo
    #: per riconoscere l'argomento dal titolo, non per cercare nel corpo — li' il nome corto
    #: sarebbe troppo largo (e' il difetto che ha riempito il blocco del progetto 12).
    corto = re.sub(r"^\d+\.\s*", "", nome).strip()
    cerca_titolo = [c for c in cerca if len(c) > 3] + ([corto] if len(corto) > 3 else [])

    for percorso in sorted(cartella.glob("DEC-*.md")):
        testo = percorso.read_text(encoding="utf-8", errors="ignore")
        if not any(c in testo for c in cerca):
            continue
        trovato = re.search(r"^#\s*(DEC-\d+)\s*[—–-]\s*(.+)$", testo, re.M)
        titolo = (trovato.group(2) if trovato else percorso.stem).strip()
        fuori.append({
            "id": trovato.group(1) if trovato else _id_corto(percorso.stem),
            "titolo": titolo,
            "in_titolo": any(c in titolo for c in cerca_titolo),
        })

    # le piu' recenti prima, poi (ordinamento stabile) quelle che hanno il progetto nel titolo
    fuori.sort(key=lambda d: d["id"], reverse=True)
    fuori.sort(key=lambda d: not d["in_titolo"])

    return fuori[:massimo]


def _cicatrici(prefissi: set[str], nome: str) -> list[str]:
    """Gli errori che nominano il progetto: le lezioni gia' pagate qui."""
    fuori: list[str] = []
    cartella = RADICE / "errori"
    if not cartella.is_dir():
        return fuori
    cerca = [f"{p}-" for p in sorted(prefissi)] + [nome]
    for percorso in sorted(cartella.glob("ERR-*.yaml")):
        testo = percorso.read_text(encoding="utf-8", errors="ignore")
        if any(c in testo for c in cerca):
            fuori.append(_id_corto(percorso.stem))
    return fuori


def _tappe(cartella: Path) -> tuple[int, str]:
    """Quante milestone ha il progetto, e quale e' l'ultima."""
    radice = cartella / "Analisi-Prompt-Report"
    if not radice.is_dir():
        return 0, ""
    trovate = [p.name for p in radice.iterdir()
               if p.is_dir() and p.name.lower().startswith("milestone")]
    if not trovate:
        return 0, ""

    def numero(nome: str) -> int:
        trovato = re.search(r"\d+", nome)
        return int(trovato.group()) if trovato else 0

    return len(trovate), sorted(trovate, key=numero)[-1]


def genera(progetto: str) -> str:
    """Il blocco generato, fra i marcatori (marcatori esclusi)."""
    cartella = _cartella(progetto)
    contratti = _contratti(cartella)
    attivi = [c for c in contratti if c["stato"] in ("active", "attivo")]
    prefissi = _prefissi(contratti)
    decisioni = _decisioni(prefissi, cartella.name)
    cicatrici = _cicatrici(prefissi, cartella.name)
    quante, ultima = _tappe(cartella)
    oggi = datetime.date.today().isoformat()

    righe = [f"<!-- scritto da tools/progetto_local.py il {oggi}: non modificare a mano -->",
             "", f"## Stato del progetto, dai registri ({oggi})", ""]

    righe.append(f"**Tappe:** {quante} milestone" + (f", l'ultima è la {ultima}." if ultima else "."))
    righe.append("")

    if attivi:
        righe.append("**Contratti attivi**")
        righe.append("")
        righe.append("| Contratto | Cosa autorizza |")
        righe.append("|---|---|")
        for contratto in attivi:
            righe.append(f"| `{contratto['id']}` | {contratto['titolo']} |")
    else:
        righe.append("**Contratti attivi:** nessuno.")
    righe.append("")

    if decisioni:
        righe.append("**Decisioni che riguardano questo progetto**")
        righe.append("")
        for decisione in decisioni:
            righe.append(f"- `{decisione['id']}` — {decisione['titolo']}")
    else:
        righe.append("**Decisioni:** nessuna che nomini il progetto.")
    righe.append("")

    if cicatrici:
        righe.append("**Cicatrici di questo progetto:** " + ", ".join(f"`{c}`" for c in cicatrici) + ".")
    else:
        righe.append("**Cicatrici di questo progetto:** nessuna registrata.")

    return "\n".join(righe) + "\n"


def _separata(testo: str) -> tuple[str, str] | None:
    """(testa, blocco) fra i marcatori. `None` se mancano o sono invertiti."""
    inizio = testo.find(INIZIO)
    fine = testo.find(FINE)
    if inizio < 0 or fine < 0 or fine < inizio:
        return None
    return testo[:inizio], testo[inizio + len(INIZIO):fine]


def controlla(progetto: str) -> tuple[str, str]:
    """(verdetto, dettaglio). Non distingue vecchio da manomesso: senza sigillo non si puo'."""
    cartella = _cartella(progetto)
    percorso = cartella / NOME
    if not percorso.is_file():
        return "assente", f"{cartella.name}: nessun {NOME}"
    try:
        testo = percorso.read_text(encoding="utf-8")
    except OSError as errore:
        return "assente", f"{cartella.name}: non si legge ({errore})"
    separata = _separata(testo)
    if separata is None:
        return "senza-marcatori", f"{cartella.name}: mancano {INIZIO} / {FINE}"
    if separata[1].strip("\n") == genera(progetto).strip("\n"):
        return "aggiornato", f"{cartella.name}: il blocco generato corrisponde ai registri"
    return "indietro", (f"{cartella.name}: il blocco generato non corrisponde ai registri — "
                        "o i registri sono cambiati, o qualcuno l'ha modificato a mano")


def render(progetto: str) -> tuple[str, str]:
    """Scrive il file: testa intatta, blocco rigenerato."""
    cartella = _cartella(progetto)
    percorso = cartella / NOME
    nuovo = genera(progetto).strip("\n")

    if not percorso.is_file():
        testa = TESTA_MINIMA.format(progetto=cartella.name)
        percorso.write_text(f"{testa}{INIZIO}\n{nuovo}\n{FINE}\n", encoding="utf-8")
        return "assente", f"{cartella.name}: creato {NOME} con la testa da riempire"

    testo = percorso.read_text(encoding="utf-8")
    separata = _separata(testo)
    if separata is None:
        # **Non si tocca**: sovrascrivere la parte scritta a mano sarebbe peggio del non fare.
        return "senza-marcatori", (f"{cartella.name}: {NOME} esiste ma non ha i marcatori — "
                                   "non l'ho toccato. Aggiungili dove deve finire la parte "
                                   "scritta a mano.")
    percorso.write_text(f"{separata[0]}{INIZIO}\n{nuovo}\n{FINE}\n", encoding="utf-8")
    return "aggiornato", f"{cartella.name}: blocco generato riscritto, la parte sopra intatta"


def main(argv: list[str] | None = None) -> int:
    argomenti = list(argv if argv is not None else sys.argv[1:])
    if not argomenti or argomenti[0] not in ("render", "check") or len(argomenti) < 2:
        print('uso: python3 tools/progetto_local.py {render|check} "<progetto>"', file=sys.stderr)
        return 2
    comando, progetto = argomenti[0], argomenti[1]
    try:
        verdetto, dettaglio = render(progetto) if comando == "render" else controlla(progetto)
    except ErroreProgetto as errore:
        print(f"  ERRORE: {errore}", file=sys.stderr)
        return 2

    print(f"  {verdetto:18} {dettaglio}")
    return {"aggiornato": 0, "indietro": 1}.get(verdetto, 2)


if __name__ == "__main__":
    raise SystemExit(main())
