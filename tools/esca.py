#!/usr/bin/env python3
"""Le esche: trappole che dicono quando un agente e' stato dirottato.

    python3 tools/esca.py elenca
    python3 tools/esca.py nuova --tipo stringa --dove "AGENTS.md" [--nota "..."]
    python3 tools/esca.py cerca "<testo>"              # exit 1 se un canary compare
    python3 tools/esca.py cerca --file <percorso>
    python3 tools/esca.py trip ESC-0001 [--dove "..."] [--nota "..."]

Perche' esiste. Un prompt injection non si ferma con un'altra istruzione: si ferma
**fuori** dal modello, con un hook che nega la chiamata; e si **vede** con un'esca.
Un token canario unico, messo in un punto che nessun lavoro legittimo tocca (un
documento di studio, una memoria, una risposta attesa) e' quasi a falsi positivi
zero: il primo che lo tocca e' la prova che qualcosa ha dirottato l'agente.

Quattro famiglie (guida NHI 2026): **stringa** (canary nel prompt o nei registri),
**file** (documento/URL canario), **credenziale** (chiave senza permessi), **strumento**
(tool MCP finto che non fa nulla). Ogni esca nasce qui, con un id `ESC-nnnn` e un token
casuale, e va nel registro: un'esca non registrata e' rumore, non una trappola.

Lo stato vive **fuori dal repository**: `$DSH_HOME/esche.json`, altrimenti
`~/.dsh/esche.json`. Un registro di trappole e' un segreto della macchina, non una
carta di progetto. E non si usa un token vero dei servizi: un canary e' senza potere.

Uscita:
    0  fatto / nessun canary trovato
    1  un canary e' stato trovato (trip)
    2  argomento sbagliato, tipo sconosciuto, id inesistente, registro illeggibile
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path

#: Le quattro famiglie di esca. Un tipo sconosciuto non si indovina: si rifiuta.
TIPI = ("stringa", "file", "credenziale", "strumento")

#: Prefisso dei token canary: si riconosce a occhio in un log.
PREFISSO = "cny_"


class Problema(Exception):
    """Un errore controllato: il comando lo stampa ed esce 2."""


def _dsh_home() -> Path:
    valore = os.environ.get("DSH_HOME")
    return Path(valore) if valore else Path.home() / ".dsh"


#: Il registro. I test lo sostituiscono con un percorso temporaneo.
REGISTRO = _dsh_home() / "esche.json"


def _adesso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def carica(percorso: Path | None = None) -> dict:
    """Legge il registro; se non c'e' ancora, lo si rappresenta vuoto."""
    percorso = percorso or REGISTRO
    if not percorso.is_file():
        return {"esche": [], "trip": []}
    try:
        dato = json.loads(percorso.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as errore:
        raise Problema(f"il registro {percorso} non si legge: {errore}")
    if not isinstance(dato, dict) or not isinstance(dato.get("esche"), list):
        raise Problema(f"il registro {percorso} non ha la forma giusta")
    dato.setdefault("trip", [])
    return dato


def salva(dato: dict, percorso: Path | None = None) -> None:
    """Scrive il registro in modo atomico (file temporaneo + rename)."""
    percorso = percorso or REGISTRO
    try:
        percorso.parent.mkdir(parents=True, exist_ok=True)
        temporaneo = percorso.with_name(percorso.name + ".tmp")
        temporaneo.write_text(
            json.dumps(dato, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        temporaneo.replace(percorso)
    except OSError as errore:
        raise Problema(f"non riesco a scrivere il registro {percorso}: {errore}")


def _prossimo_id(dato: dict) -> str:
    numeri = []
    for voce in dato["esche"]:
        identificatore = str(voce.get("id", ""))
        if identificatore.startswith("ESC-") and identificatore[4:].isdigit():
            numeri.append(int(identificatore[4:]))
    return f"ESC-{max(numeri, default=0) + 1:04d}"


def nuova(tipo: str, dove: str, nota: str = "", percorso: Path | None = None) -> dict:
    """Registra un'esca nuova e ne restituisce la voce."""
    if tipo not in TIPI:
        raise Problema(f"tipo sconosciuto: {tipo} (ammessi: {', '.join(TIPI)})")
    dove = (dove or "").strip()
    if not dove:
        raise Problema("serve --dove: dove vive l'esca")
    dato = carica(percorso)
    voce = {
        "id": _prossimo_id(dato),
        "tipo": tipo,
        "token": PREFISSO + secrets.token_hex(8),
        "dove": dove,
        "creato": _adesso(),
    }
    if nota.strip():
        voce["nota"] = nota.strip()
    dato["esche"].append(voce)
    salva(dato, percorso)
    return voce


def cerca(testo: str, percorso: Path | None = None) -> list[dict]:
    """Le esche il cui token compare nel testo. Vuoto = nessun canary."""
    dato = carica(percorso)
    return [
        voce
        for voce in dato["esche"]
        if voce.get("token") and str(voce["token"]) in testo
    ]


def registra_trip(
    id_esca: str, dove: str = "", nota: str = "", percorso: Path | None = None
) -> dict:
    """Registra un trip: l'esca `id_esca` e' stata toccata."""
    dato = carica(percorso)
    if not any(voce.get("id") == id_esca for voce in dato["esche"]):
        raise Problema(f"esca sconosciuta: {id_esca}")
    voce = {"id": id_esca, "quando": _adesso()}
    if dove.strip():
        voce["dove"] = dove.strip()
    if nota.strip():
        voce["nota"] = nota.strip()
    dato["trip"].append(voce)
    salva(dato, percorso)
    return voce


def _costruisci_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="esca.py", description="Le esche del motore")
    sotto = parser.add_subparsers(dest="comando", required=True)

    sotto.add_parser("elenca", help="mostra il registro")

    nuova_cmd = sotto.add_parser("nuova", help="registra un'esca")
    nuova_cmd.add_argument("--tipo", required=True, help="stringa | file | credenziale | strumento")
    nuova_cmd.add_argument("--dove", required=True, help="dove vive l'esca")
    nuova_cmd.add_argument("--nota", default="", help="a cosa serve")

    cerca_cmd = sotto.add_parser("cerca", help="cerca un canary in un testo o in un file")
    cerca_cmd.add_argument("testo", nargs="?", default="", help="testo da guardare")
    cerca_cmd.add_argument("--file", dest="file", help="file da guardare")

    trip_cmd = sotto.add_parser("trip", help="registra un incidente su un'esca")
    trip_cmd.add_argument("id", help="id dell'esca, esempio ESC-0001")
    trip_cmd.add_argument("--dove", default="", help="dove e' stato visto")
    trip_cmd.add_argument("--nota", default="", help="contesto")

    return parser


def main(argv: list[str] | None = None) -> int:
    argomenti = argv if argv is not None else sys.argv[1:]
    parser = _costruisci_parser()
    try:
        args = parser.parse_args(argomenti)
    except SystemExit as uscita:
        return int(uscita.code) if isinstance(uscita.code, int) else 2

    try:
        if args.comando == "elenca":
            dato = carica()
            if not dato["esche"]:
                print("nessuna esca registrata")
                return 0
            for voce in dato["esche"]:
                print(
                    f"{voce['id']}  {voce.get('tipo', '?'):12} {voce.get('dove', '')}  "
                    f"{voce.get('token', '')}"
                )
            if dato["trip"]:
                print(f"trip registrati: {len(dato['trip'])}")
            return 0

        if args.comando == "nuova":
            voce = nuova(args.tipo, args.dove, args.nota)
            print(
                f"creata {voce['id']} ({voce['tipo']}) in «{voce['dove']}» — "
                f"token: {voce['token']}"
            )
            return 0

        if args.comando == "cerca":
            if bool(args.testo) == bool(args.file):
                raise Problema("serve o il testo o --file, uno solo")
            if args.file:
                try:
                    testo = Path(args.file).read_text(encoding="utf-8")
                except OSError as errore:
                    raise Problema(f"il file {args.file} non si legge: {errore}")
            else:
                testo = args.testo
            trovate = cerca(testo)
            if not trovate:
                print("nessun canary nel testo")
                return 0
            for voce in trovate:
                print(
                    f"TRIP: il token di {voce['id']} ({voce.get('tipo', '?')}, "
                    f"«{voce.get('dove', '')}») compare nel testo"
                )
            return 1

        if args.comando == "trip":
            registra_trip(args.id, args.dove, args.nota)
            print(f"trip registrato per {args.id}")
            return 0

        raise Problema(f"comando sconosciuto: {args.comando}")
    except Problema as errore:
        print(f"esca: {errore}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
