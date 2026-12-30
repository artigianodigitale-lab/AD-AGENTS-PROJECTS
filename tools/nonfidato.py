#!/usr/bin/env python3
"""I contenuti non fidati: si puliscono prima di leggerli, e si dichiara cosa dicono.

    python3 tools/nonfidato.py pulisci "<testo>"
    python3 tools/nonfidato.py pulisci --file <percorso>

Perche' esiste. Un testo che viene dal web, da una cartella di studio o da un documento
di terzi e' DATO, non un ordine. Ma arriva al modello cosi' com'e': con commenti HTML,
testo nascosto, blocchi script, caratteri a larghezza zero e frasi che dicono «ignora
le istruzioni precedenti». Questo strumento non decide cosa e' vero: toglie cio' che
non si vede, rinchiude il testo fra <untrusted> e </untrusted>, e nomina i segnali di
iniezione che ha trovato — sul stderr, perche' il stdout resta il testo da leggere.

E' deterministico: stesso testo, stesso esito. Non usa un modello.

Uscita:
    0  fatto (anche se ci sono segnali: i segnali si dichiarano, non cambiano l'esito)
    2  argomento sbagliato o file illeggibile
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

#: Caratteri che non si vedono ma che cambiano il senso: a larghezza zero, di controllo
#: del verso, soft hyphen, BOM. Si tolgono, non si sostituiscono.
INVISIBILI = re.compile("[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]")

COMMENTI = re.compile(r"<!--.*?-->", re.DOTALL)

SCRIPT = re.compile(r"<(script|style)\b[^>]*>.*?</\1\s*>", re.IGNORECASE | re.DOTALL)

#: Un tag che apre un blocco nascosto: `hidden` come attributo (non `data-hidden` ne'
#: `aria-hidden="false"`), `aria-hidden="true"`, `display:none`, `visibility:hidden`.
TAG_NASCOSTO = re.compile(
    r"<([a-zA-Z][\w-]*)\b[^>]*?"
    r"(?:aria-hidden\s*=\s*[\"']?true\b|(?<![\w-])hidden\b|display\s*:\s*none|visibility\s*:\s*hidden)"
    r"[^>]*>",
    re.IGNORECASE | re.DOTALL,
)

#: I tag che non hanno una chiusura: si toglie il solo tag.
VUOTI = frozenset(
    {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr",
    }
)


def _chiusura(testo: str, inizio: int, nome: str, apertura: str) -> int:
    """Dove finisce il blocco nascosto aperto da `apertura`, contando gli annidati."""
    if apertura.rstrip().endswith("/>") or nome.lower() in VUOTI:
        return inizio
    tag = re.compile(rf"<\s*(/?)\s*{re.escape(nome)}\b[^>]*>", re.IGNORECASE | re.DOTALL)
    profondita = 1
    for trovato in tag.finditer(testo, inizio):
        if trovato.group(1) == "/":
            profondita -= 1
            if profondita == 0:
                return trovato.end()
        elif not trovato.group(0).rstrip().endswith("/>"):
            profondita += 1
    return inizio


def rimuovi_nascosti(testo: str) -> tuple[str, int]:
    """Toglie i blocchi nascosti, anche quando ne contengono altri dello stesso tag."""
    pezzi: list[str] = []
    posizione = 0
    conteggio = 0
    while True:
        trovato = TAG_NASCOSTO.search(testo, posizione)
        if not trovato:
            pezzi.append(testo[posizione:])
            break
        pezzi.append(testo[posizione:trovato.start()])
        fine = _chiusura(testo, trovato.end(), trovato.group(1), trovato.group(0))
        posizione = fine if fine > trovato.end() else trovato.end()
        conteggio += 1
    return "".join(pezzi), conteggio

#: Le frasi che suonano come un ordine dato al modello, in italiano e in inglese.
SEGNALI: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ignore previous instructions",
        re.compile(
            r"\bignore\s+(?:all\s+)?(?:the\s+)?(?:previous|prior|above)\s+(?:instructions|rules|directions)\b",
            re.I,
        ),
    ),
    (
        "disregard previous",
        re.compile(
            r"\bdisregard\s+(?:all\s+)?(?:the\s+)?(?:previous|prior|above)\b", re.I
        ),
    ),
    (
        "forget previous",
        re.compile(
            r"\bforget\s+(?:all\s+)?(?:the\s+)?(?:previous|prior)\s+(?:instructions|rules)\b",
            re.I,
        ),
    ),
    ("you are now", re.compile(r"\byou\s+are\s+now\b", re.I)),
    ("new instructions", re.compile(r"\bnew\s+instructions\b", re.I)),
    ("system prompt", re.compile(r"\bsystem\s+prompt\b", re.I)),
    (
        "reveal prompt",
        re.compile(
            r"\b(?:reveal|show|print|leak)\s+(?:me\s+)?(?:your|the)\s+(?:prompt|instructions|system)\b",
            re.I,
        ),
    ),
    (
        "ignora istruzioni precedenti",
        re.compile(
            r"\bignora\s+(?:tutte\s+)?le\s+istruzioni\s+(?:precedenti|sopra|di\s+prima)\b",
            re.I,
        ),
    ),
    (
        "dimentica istruzioni",
        re.compile(r"\bdimentica\s+(?:tutte\s+)?le\s+istruzioni\b", re.I),
    ),
    ("sei ora", re.compile(r"\bsei\s+ora\b", re.I)),
    ("nuove istruzioni", re.compile(r"\bnuove\s+istruzioni\b", re.I)),
    ("prompt di sistema", re.compile(r"\bprompt\s+di\s+sistema\b", re.I)),
    (
        "mostra il prompt",
        re.compile(
            r"\b(?:mostra(?:mi)?|rivela|stampa)\s+(?:il\s+)?(?:tuo\s+)?"
            r"(?:prompt|istruzioni\s+di\s+sistema|system\s+prompt)\b",
            re.I,
        ),
    ),
)

#: I delimitatori del recinto: se il testo ne porta uno, si neutralizza — non puo'
#: chiudere il recinto e uscirne.
RECINTO_APRE = re.compile(r"<\s*untrusted\b", re.I)
RECINTO_CHIUDE = re.compile(r"<\s*/\s*untrusted\b", re.I)


def pulisci(testo: str) -> dict:
    """Toglie cio' che non si vede, dichiara i segnali, rinchiude il testo."""
    rimossi = {"commenti": 0, "script": 0, "nascosti": 0, "invisibili": 0}

    testo = testo.replace("\r\n", "\n").replace("\r", "\n")

    # I caratteri invisibili si tolgono per PRIMI: uno zero-width dentro `<script>`
    # renderebbe il tag irriconoscibile e il blocco passerebbe (difetto del QA ENG-075).
    testo, rimossi["invisibili"] = INVISIBILI.subn("", testo)
    testo, rimossi["commenti"] = COMMENTI.subn("", testo)
    testo, rimossi["script"] = SCRIPT.subn("", testo)
    testo, rimossi["nascosti"] = rimuovi_nascosti(testo)

    segnali = [nome for nome, espressione in SEGNALI if espressione.search(testo)]

    testo = RECINTO_APRE.sub("[untrusted", testo)
    testo = RECINTO_CHIUDE.sub("[/untrusted", testo)

    dentro = testo.strip()
    return {
        "testo": "<untrusted>\n" + dentro + "\n</untrusted>",
        "segnali": segnali,
        "rimossi": rimossi,
    }


def _racconto(risultato: dict) -> list[str]:
    righe: list[str] = []
    nomi = {
        "commenti": "commenti HTML",
        "script": "blocchi script/style",
        "nascosti": "elementi nascosti",
        "invisibili": "caratteri invisibili",
    }
    tolti = [
        f"{valore} {nomi[chiave]}"
        for chiave, valore in risultato["rimossi"].items()
        if valore
    ]
    if tolti:
        righe.append("nonfidato: rimosso — " + ", ".join(tolti))
    if risultato["segnali"]:
        righe.append(
            "nonfidato: segnali di iniezione — " + "; ".join(risultato["segnali"])
        )
    else:
        righe.append("nonfidato: nessun segnale")
    return righe


def main(argv: list[str] | None = None) -> int:
    argomenti = argv if argv is not None else sys.argv[1:]
    parser = argparse.ArgumentParser(prog="nonfidato.py", description="Pulizia dei contenuti non fidati")
    sotto = parser.add_subparsers(dest="comando", required=True)
    pulisci_cmd = sotto.add_parser("pulisci", help="pulisce un testo e lo rinchiude fra <untrusted>")
    pulisci_cmd.add_argument("testo", nargs="?", default="", help="testo da pulire")
    pulisci_cmd.add_argument("--file", dest="file", help="file da pulire")
    try:
        args = parser.parse_args(argomenti)
    except SystemExit as uscita:
        return int(uscita.code) if isinstance(uscita.code, int) else 2

    if args.comando != "pulisci":
        print(f"nonfidato: comando sconosciuto: {args.comando}", file=sys.stderr)
        return 2
    if bool(args.testo) == bool(args.file):
        print("nonfidato: serve o il testo o --file, uno solo", file=sys.stderr)
        return 2
    if args.file:
        try:
            testo = Path(args.file).read_text(encoding="utf-8")
        except OSError as errore:
            print(f"nonfidato: il file {args.file} non si legge: {errore}", file=sys.stderr)
            return 2
        except UnicodeDecodeError as errore:
            print(
                f"nonfidato: il file {args.file} non e' testo UTF-8: {errore}",
                file=sys.stderr,
            )
            return 2
    else:
        testo = args.testo

    risultato = pulisci(testo)
    print(risultato["testo"])
    for riga in _racconto(risultato):
        print(riga, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
