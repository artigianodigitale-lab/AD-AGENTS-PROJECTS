#!/usr/bin/env python3
"""Cosa si e' mosso da quando questa chat e' partita (`DEC-0148`).

## Il problema

`accendi.py` dice se il motore e' acceso, e vale in una chat nuova e in una vecchia. Ma **non
dice cosa e' cambiato da quando la chat e' partita**: in una sessione lunga l'agente ha in
contesto le regole di ieri e non ha modo di saperlo. Il 2026-12-11 la costituzione e' passata
da 34 KB a 26 KB e si e' aggiunto `APPROFONDIMENTI.md` **mentre la sessione girava**.

Un agente che lavora con le regole di ieri e non lo sa e' peggio di uno che non ha letto
niente: il secondo si vede, il primo no.

## Due cose diverse, e vanno tenute diverse

- **rileggere adesso** — la costituzione, gli approfondimenti, le skill: e' il testo che cambia
  come l'agente si comporta;
- **sapere che esiste** — un contratto nuovo, una decisione nuova, un errore nuovo: non serve
  leggerli, serve sapere che ci sono.

## Uso

    python3 tools/rinnova.py --segna        # registra il punto di riferimento (adesso)
    python3 tools/rinnova.py                # cosa si e' mosso da quel punto
    python3 tools/rinnova.py --da 2026-12-11T07:00
    python3 tools/rinnova.py --json

Esiti: **0** niente di nuovo · **1** c'e' qualcosa da rileggere o da sapere · **2** errore.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import tempfile
from pathlib import Path

RADICE = Path(__file__).resolve().parents[1]
#: Fuori dal repository, di proposito: e' la memoria di una sessione, non un registro del
#: motore. Un file di stato dentro il repo entrerebbe nei commit e cambierebbe a ogni chat.
STATO = Path.home() / ".dsh" / "rinnova.json"

#: Il testo che cambia **come l'agente si comporta**. Se cambia, va riletto.
DA_RILEGGERE = (
    ".brain/COSTITUZIONE.md",
    ".brain/APPROFONDIMENTI.md",
)

#: Le cartelle dei registri: non serve leggerle, serve sapere che sono cresciute.
#:
#: L'estensione e' dichiarata per registro e **non** e' la stessa per tutti: `DECISIONI/` sono
#: `.md`, gli altri `.yaml`. Il primo giro contava `*.yaml` per tutti e riportava «decisioni: 0»
#: mentre ce n'erano 150 — un falso verde proprio sulla promessa centrale del comando, trovato
#: dalla revisione indipendente (`evidenze/ENG-069-QA.yaml`).
DA_SAPERE = (
    ("contratti", "contratti", "*.yaml"),
    ("approvazioni", "approvazioni", "*.yaml"),
    ("DECISIONI", "decisioni", "*.md"),
    ("errori", "errori", "*.yaml"),
)


class ErroreStato(Exception):
    """Lo stato c'e' ma non si legge. Si dichiara: fingere «niente di nuovo» sarebbe peggio."""


def _impronta(percorso: Path) -> dict:
    """Dimensione e ora di modifica. `None` se il file non c'e' (nuovo o cancellato)."""
    try:
        dati = percorso.stat()
    except OSError:
        return {"esiste": False, "byte": 0, "mtime": 0.0}
    return {"esiste": True, "byte": dati.st_size, "mtime": dati.st_mtime}


def _skill() -> dict[str, dict]:
    """Le skill collegate: anche loro cambiano come si comporta l'agente."""
    cartella = RADICE / ".brain" / "skills"
    fuori: dict[str, dict] = {}
    if not cartella.is_dir():
        return fuori
    for percorso in sorted(cartella.glob("*/SKILL.md")):
        fuori[f".brain/skills/{percorso.parent.name}/SKILL.md"] = _impronta(percorso)
    return fuori


def istantanea() -> dict:
    """Lo stato di adesso: cosa si legge, quante voci nei registri."""
    adesso = datetime.datetime.now().astimezone().replace(microsecond=0)
    return {
        "quando": adesso.isoformat(),
        "file": {rel: _impronta(RADICE / rel) for rel in DA_RILEGGERE},
        "skill": _skill(),
        "registri": {
            chiave: sum(1 for _ in (RADICE / cartella).rglob(estensione))
            if (RADICE / cartella).is_dir()
            else 0
            for cartella, chiave, estensione in DA_SAPERE
        },
    }


def leggi_stato() -> dict | None:
    """Il punto di riferimento. `None` se non c'e' mai stato."""
    if not STATO.is_file():
        return None
    try:
        dati = json.loads(STATO.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        raise ErroreStato(f"lo stato esiste ma non si legge: {STATO}\n  {e}") from e
    if not isinstance(dati, dict) or "quando" not in dati:
        raise ErroreStato(f"lo stato non ha la forma attesa (manca «quando»): {STATO}")
    return dati


def scrivi_stato(dati: dict) -> None:
    """Scrittura atomica: un'interruzione non deve lasciare uno stato mezzo scritto.

    Un file di stato corrotto non e' un fastidio: e' la differenza fra «niente di nuovo» e
    «non lo so», e il primo dei due e' una bugia.
    """
    STATO.parent.mkdir(parents=True, exist_ok=True)
    descrittore, temporaneo = tempfile.mkstemp(dir=str(STATO.parent), prefix=".rinnova-")
    try:
        with os.fdopen(descrittore, "w", encoding="utf-8") as fuoco:
            json.dump(dati, fuoco, ensure_ascii=False, indent=2)
            fuoco.write("\n")
            fuoco.flush()
            os.fsync(fuoco.fileno())
        os.replace(temporaneo, STATO)
    except BaseException:
        Path(temporaneo).unlink(missing_ok=True)
        raise


def _quando(valore: object) -> datetime.datetime | None:
    """Una data si legge come data, non si confronta come testo.

    La stessa lezione di `ENG-067`: `"2026-5-05" > "2026-10-01"` e' vero per un calcolatore e
    falso per un calendario.
    """
    testo = str(valore or "").strip()
    if not testo:
        return None
    try:
        return datetime.datetime.fromisoformat(testo)
    except ValueError:
        return None


def confronta(prima: dict, adesso: dict, dopo: datetime.datetime | None = None) -> dict:
    """(da rileggere, da sapere) fra due istantanee, o dopo un momento dato.

    Con `dopo` il confronto e' una **soglia**: conta cio' che e' stato toccato *dopo* quel
    momento, non cio' che e' diverso. Il primo giro usava `mtime != momento`, che con una data
    nel futuro elencava **tutto** — l'opposto di quello che serve — e con una nel passato non
    elencava niente di sensato.
    """
    rileggere, sapere = [], []

    def _dopo(voce: dict) -> bool:
        if dopo is None:
            return True
        return float(voce.get("mtime") or 0) > dopo.timestamp()

    for rel, ora in adesso["file"].items():
        prima_voce = (prima.get("file") or {}).get(rel) or {"esiste": False, "byte": 0}
        if not ora["esiste"] and prima_voce.get("esiste"):
            rileggere.append({"file": rel, "cosa": "cancellato", "byte": 0})
        elif ora["esiste"] and not prima_voce.get("esiste"):
            if _dopo(ora):
                rileggere.append({"file": rel, "cosa": "nuovo", "byte": ora["byte"]})
        elif ora.get("mtime") != prima_voce.get("mtime") and _dopo(ora):
            rileggere.append(
                {"file": rel, "cosa": "modificato", "byte": ora["byte"],
                 "prima": prima_voce.get("byte", 0)}
            )

    # Le skill: l'unione delle due istantanee. Una skill **cancellata** non e' nella seconda,
    # quindi guardare solo quella la faceva sparire dal resoconto — un altro falso verde
    # trovato dalla revisione.
    for rel in set(adesso["skill"]) | set((prima.get("skill") or {})):
        ora = adesso["skill"].get(rel)
        prima_voce = (prima.get("skill") or {}).get(rel)
        if ora is None and prima_voce is not None:
            rileggere.append({"file": rel, "cosa": "skill cancellata", "byte": 0})
        elif ora is not None and prima_voce is None:
            if _dopo(ora):
                rileggere.append({"file": rel, "cosa": "nuova skill", "byte": ora["byte"]})
        elif ora is not None and prima_voce is not None:
            if ora.get("mtime") != prima_voce.get("mtime") and _dopo(ora):
                rileggere.append({"file": rel, "cosa": "skill modificata", "byte": ora["byte"]})

    # Con una soglia non c'e' una fotografia dei registri a quel momento: non si confrontano.
    # Dirlo e' meglio che riportare un «niente di nuovo» che non e' stato misurato.
    if dopo is None:
        for chiave, quanti in adesso["registri"].items():
            prima_quanti = (prima.get("registri") or {}).get(chiave)
            if prima_quanti is None:
                continue
            if quanti != prima_quanti:
                sapere.append({"registro": chiave, "adesso": quanti, "prima": prima_quanti})

    return {"rileggere": rileggere, "sapere": sapere, "registri_confrontati": dopo is None}


# ----------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    analizzatore = argparse.ArgumentParser(
        description="Cosa si e' mosso da quando questa chat e' partita (DEC-0148).",
        epilog="Esiti: 0 niente di nuovo · 1 c'e' qualcosa · 2 errore.",
    )
    analizzatore.add_argument("--segna", action="store_true",
                              help="registra adesso come punto di riferimento")
    analizzatore.add_argument("--da", metavar="ISO",
                              help="confronta con questo momento invece che col punto registrato")
    analizzatore.add_argument("--json", action="store_true")
    argomenti = analizzatore.parse_args(argv)

    try:
        if argomenti.segna:
            adesso = istantanea()
            scrivi_stato(adesso)
            if argomenti.json:
                print(json.dumps({"segnato": adesso["quando"]}, ensure_ascii=False))
            else:
                print(f"  punto di riferimento registrato: {adesso['quando']}")
                print("  da qui in poi `python3 tools/rinnova.py` dice cosa si e' mosso.")
            return 0

        adesso = istantanea()

        if argomenti.da:
            momento = _quando(argomenti.da)
            if momento is None:
                print(f"  data non leggibile: «{argomenti.da}» (serve ISO, es. 2026-12-11T07:00)",
                      file=sys.stderr)
                return 2
            prima_vera = {"quando": momento.isoformat()}
            novita = confronta(prima_vera, adesso, dopo=momento)
        else:
            prima = leggi_stato()
            if prima is None:
                scrivi_stato(adesso)
                if argomenti.json:
                    print(json.dumps({"primo_giro": True, "segnato": adesso["quando"]},
                                     ensure_ascii=False))
                else:
                    print("  nessun punto di riferimento: l'ho registrato adesso.")
                    print(f"  {adesso['quando']} — da qui in poi questo comando dice cosa cambia.")
                return 0
            prima_vera = prima
            novita = confronta(prima_vera, adesso)

        rileggere, sapere = novita["rileggere"], novita["sapere"]

        if argomenti.json:
            print(json.dumps({**novita, "da": prima_vera.get("quando"),
                              "a": adesso["quando"]}, ensure_ascii=False))
            return 1 if (rileggere or sapere) else 0

        print(f"  da {prima_vera.get('quando')} a {adesso['quando']}")
        if not novita.get("registri_confrontati", True):
            print("  (con --da i registri non si confrontano: non c'e' una fotografia di quel "
                  "momento)")
        if not rileggere and not sapere:
            print("\n  niente di nuovo: quello che hai letto vale ancora.")
            return 0

        if rileggere:
            print("\n  RILEGGERE ADESSO — cambia come ti comporti")
            for voce in rileggere:
                extra = ""
                if voce["cosa"] == "modificato" and voce.get("prima"):
                    delta = voce["byte"] - voce["prima"]
                    extra = f" ({voce['prima']} -> {voce['byte']} byte, {delta:+d})"
                print(f"    {voce['file']:44} {voce['cosa']}{extra}")

        if sapere:
            print("\n  SAPERE CHE ESISTE — non serve leggerlo")
            for voce in sapere:
                delta = voce["adesso"] - voce["prima"]
                print(f"    {voce['registro']:14} {voce['adesso']} ({delta:+d})")

        print()
        return 1

    except ErroreStato as e:
        # Si dichiara **e si ricrea**: uno stato illeggibile non si ripara a mano, si butta.
        # Ma il confronto con il punto precedente e' perso, e va detto — altrimenti il
        # prossimo giro direbbe «niente di nuovo» su un passato che nessuno ha visto.
        print(f"  ERRORE: {e}", file=sys.stderr)
        try:
            scrivi_stato(istantanea())
            print("  L'ho ricreato da adesso: il confronto con il punto precedente e' perso.",
                  file=sys.stderr)
        except OSError as errore:
            print(f"  E non riesco a riscriverlo: {errore}", file=sys.stderr)
        return 2
    except OSError as errore:
        # `~/.dsh` non scrivibile: e' un errore d'ambiente, non un guasto dello strumento.
        # Deve uscire 2 e dirlo, non lasciare un traceback che sembra un difetto del codice.
        print(f"  ERRORE: non riesco a scrivere in {STATO.parent}: {errore}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
