#!/usr/bin/env python3
"""Engram — cercare nei registri prima di chiamare il modello (`DEC-0144`).

## Il problema che chiude

DeepSeek, nel paper di Engram (arXiv 2601.07372), dice la cosa meglio di come la diremmo
noi:

    «Mentre il Mixture-of-Experts scala la capacità tramite computation condizionale, i
    Transformer mancano di una primitiva nativa per il lookup di conoscenza, e sono
    costretti a simulare inefficientemente il retrieval attraverso il calcolo.»

AAP i registri ce li ha: `errori/`, `DECISIONI/`, `contratti/`, `evidenze/`. Ma li legge
**a mano**, quando l'agente si ricorda di farlo — e quando non se lo ricorda, ripaga il
modello per ri-derivare una risposta che era già scritta. Questo strumento rende il lookup
meccanico: una domanda già risolta costa **zero token**.

## Cosa NON è

- **Non chiama un modello.** È deterministico per progetto: se un giorno servisse un
  embedding per la ricerca semantica, sarà un'altra card e un altro consenso.
- **Non è un RAG.** Non scorre documenti né spezza testi: confronta una domanda
  normalizzata con le domande che qualcuno ha già registrato.
- **Non rende il modello più intelligente.** Risparmia i token spesi a rigenerare cose già
  scritte. La differenza conta, e va detta.

## Dove vive la cache

`~/.dsh/engram/engram.json`, **fuori dal repository**. È stato per-macchina, non contenuto
del motore: metterlo nella radice avrebbe richiesto di dichiarare una nuova cartella macchina
in `tools/ad_scope.py`, che appartiene a un altro contract. Una modifica alla governance per
una cache sarebbe sproporzionata (`DEC-0054`: meglio restringere il raggio che accavallarsi).

## Uso

    python3 tools/engram.py cerca "come si chiude un gate?"     # esce 0 se c'è
    python3 tools/engram.py impara "domanda" "risposta"
    python3 tools/engram.py cerca "..." --simile 0.8            # quasi uguale
    python3 tools/engram.py stat
    python3 tools/engram.py elenca
    python3 tools/engram.py dimentica "domanda"

Esiti: **0** trovata · **1** non trovata · **2** errore d'uso.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import sys
import tempfile
import unicodedata

import yaml
from datetime import datetime, timezone
from pathlib import Path

RADICE = Path(__file__).resolve().parents[1]
RADICE_CACHE = Path.home() / ".dsh" / "engram"
ARCHIVIO = RADICE_CACHE / "engram.json"
VERSIONE_ARCHIVIO = 1

#: Sotto questa soglia due domande non sono «la stessa domanda». 0,80 significa
#: «molto simili ma non identiche»: più basso accoppia cose diverse, più alto non trova
#: niente di utile.
SOGLIA_SIMILE_DEFAULT = 0.80


class ErroreArchivio(Exception):
    """L'archivio c'è ma non si legge. Non si sovrascrive: si dichiara."""


# ----------------------------------------------------------------------
# Normalizzazione
# ----------------------------------------------------------------------

def normalizza(testo: str) -> str:
    """La forma su cui si confronta: minuscole, senza accenti, spazi singoli.

    Perché non il testo com'è scritto: la stessa domanda arriva con maiuscole diverse
    («Come si chiude un gate?» / «come si chiude un gate»), con accenti diversi
    («perché» / «perche»), e con spazi doppi. Se la chiave fosse il testo grezzo, ogni
    variante sarebbe una voce nuova e l'archivio si riempirebbe di duplicati che non si
    trovano a vicenda.
    """
    testo = unicodedata.normalize("NFKD", testo)
    testo = "".join(c for c in testo if not unicodedata.combining(c))
    testo = testo.lower()
    # La punteggiatura non distingue una domanda dall'altra: la si toglie.
    testo = "".join(" " if c in "?!.,;:\"'()[]{}«»…" else c for c in testo)
    return " ".join(testo.split())


def chiave_di(domanda: str) -> str:
    """L'impronta della domanda normalizzata: è la chiave dell'archivio."""
    return hashlib.sha256(normalizza(domanda).encode("utf-8")).hexdigest()[:16]


def adesso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# ----------------------------------------------------------------------
# Archivio
# ----------------------------------------------------------------------

def leggi() -> dict:
    """L'archivio, o uno vuoto se non c'è.

    Un archivio illeggibile **non** viene sovrascritto di nascosto: si solleva
    `ErroreArchivio`. Il 2026-11-11 un registro corrotto è stato azzerato in silenzio da
    uno strumento che «riparava»: la lezione è che un danno dichiarato si può riparare,
    un danno silenzioso no.
    """
    if not ARCHIVIO.is_file():
        return {"versione": VERSIONE_ARCHIVIO, "voci": {}}
    try:
        dati = json.loads(ARCHIVIO.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        raise ErroreArchivio(
            f"l'archivio esiste ma non si legge: {ARCHIVIO}\n  {e}\n"
            "  Non lo sovrascrivo: riparalo o spostalo a mano."
        ) from e
    if not isinstance(dati, dict) or not isinstance(dati.get("voci"), dict):
        raise ErroreArchivio(
            f"l'archivio ha una forma inattesa: {ARCHIVIO}\n"
            "  Attesa: {\"versione\": N, \"voci\": {...}}"
        )
    return dati


def scrivi(dati: dict) -> None:
    """Scrittura atomica: file temporaneo nella stessa cartella, poi `os.replace`.

    `os.replace` è atomico sullo stesso filesystem: chi legge vede O il vecchio O il nuovo,
    mai un file a metà. Scrivere direttamente sopra l'archivio lascerebbe, a un'interruzione,
    un JSON troncato — e un archivio troncato è un archivio perso. È la stessa lezione di
    `GOV-031` sugli ID: la protezione sta nell'operazione, non nella buona volontà.
    """
    RADICE_CACHE.mkdir(parents=True, exist_ok=True)
    descrittore, temporaneo = tempfile.mkstemp(dir=str(RADICE_CACHE), prefix=".engram-", suffix=".tmp")
    try:
        with os.fdopen(descrittore, "w", encoding="utf-8") as f:
            json.dump(dati, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporaneo, ARCHIVIO)
    except BaseException:
        try:
            os.unlink(temporaneo)
        except OSError:
            pass
        raise


# ----------------------------------------------------------------------
# Comandi
# ----------------------------------------------------------------------

def impara(domanda: str, risposta: str) -> dict:
    """Salva una voce. Se la domanda c'era già, aggiorna la risposta."""
    if not normalizza(domanda):
        raise ValueError("la domanda è vuota dopo la normalizzazione")
    dati = leggi()
    chiave = chiave_di(domanda)
    voce = dati["voci"].get(chiave)
    if voce is None:
        voce = {"domanda": domanda.strip(), "risposta": risposta.strip(),
                "creato": adesso(), "usi": 0, "ultimo_uso": None}
    else:
        voce["risposta"] = risposta.strip()
        voce["aggiornato"] = adesso()
    dati["voci"][chiave] = voce
    scrivi(dati)
    return voce


def _registra_uso(dati: dict, chiave: str) -> None:
    voce = dati["voci"].get(chiave)
    if voce is None:
        return
    voce["usi"] = int(voce.get("usi", 0)) + 1
    voce["ultimo_uso"] = adesso()
    scrivi(dati)


def cerca(domanda: str, soglia_simile: float | None = None) -> dict | None:
    """La voce che corrisponde, o `None`.

    Prima si cerca l'identica (dopo normalizzazione). Poi, solo se richiesto, la più vicina
    sopra la soglia. Fra le due vince sempre l'identica: una risposta «quasi giusta» detta
    con sicurezza è peggio di nessuna risposta.
    """
    dati = leggi()
    chiave = chiave_di(domanda)
    if chiave in dati["voci"]:
        _registra_uso(dati, chiave)
        return dati["voci"][chiave]
    if not soglia_simile:
        return None
    cercata = normalizza(domanda)
    migliore: tuple[float, str] | None = None
    for k, voce in dati["voci"].items():
        punteggio = difflib.SequenceMatcher(None, cercata, normalizza(voce["domanda"])).ratio()
        if punteggio >= soglia_simile and (migliore is None or punteggio > migliore[0]):
            migliore = (punteggio, k)
    if migliore is None:
        return None
    _registra_uso(dati, migliore[1])
    voce = dict(dati["voci"][migliore[1]])
    voce["somiglianza"] = round(migliore[0], 3)
    return voce


def dimentica(domanda: str) -> bool:
    dati = leggi()
    chiave = chiave_di(domanda)
    if chiave not in dati["voci"]:
        return False
    del dati["voci"][chiave]
    scrivi(dati)
    return True


def stat() -> dict:
    dati = leggi()
    voci = dati["voci"]
    usi = [int(v.get("usi", 0)) for v in voci.values()]
    return {
        "voci": len(voci),
        "usi_totali": sum(usi),
        "voci_mai_usate": sum(1 for u in usi if u == 0),
        "risparmi": sum(usi),  # ogni uso è una chiamata al modello evitata
        "archivio": str(ARCHIVIO),
        "esiste": ARCHIVIO.is_file(),
    }


# ----------------------------------------------------------------------
# Ricerca per parole: dentro la domanda E dentro la risposta
# ----------------------------------------------------------------------

def cerca_parole(testo: str, limite: int = 8) -> list[dict]:
    """Le voci che contengono **tutte** le parole cercate, domanda o risposta.

    Perché serve oltre alla ricerca esatta: le 118 voci importate dal registro errori
    hanno per domanda un'etichetta breve («orari inventati»), ma chi cerca scrive quello
    che gli è successo («gli orari dichiarati sono nel futuro»). La ricerca esatta non
    troverebbe niente; questa trova la voce perché le parole stanno nella risposta.

    Tutte le parole, non una: con «o» qualunque voce che nomina «il» uscirebbe.
    """
    parole = [p for p in normalizza(testo).split() if len(p) > 2]
    if not parole:
        return []
    dati = leggi()
    risultati: list[tuple[int, dict]] = []
    for voce in dati["voci"].values():
        testo_voce = normalizza(voce["domanda"] + " " + voce["risposta"])
        if all(p in testo_voce for p in parole):
            risultati.append((int(voce.get("usi", 0)), voce))
    risultati.sort(key=lambda coppia: -coppia[0])
    return [voce for _, voce in risultati[:limite]]


# ----------------------------------------------------------------------
# Importazione dai registri
# ----------------------------------------------------------------------

#: La domanda che si ricava da un errore è la sua etichetta: `# ERR-0007 — lettore
#: sbagliato` diventa «lettore sbagliato». È breve, ma è ciò che un umano scriverebbe
#: per ritrovarlo, e la ricerca per parole copre il resto.
INTESTAZIONE_ERR = re.compile(r"^#\s*ERR-[\dA-Za-z-]+\s*[—-]\s*(.+)$", re.MULTILINE)


def _testo(valore) -> str:
    if valore is None:
        return ""
    if isinstance(valore, str):
        return valore.strip()
    return str(valore).strip()


def leggi_errore(percorso: Path) -> dict | None:
    """Trasforma un file `errori/ERR-*.yaml` in una voce Engram. `None` se non si legge."""
    try:
        grezzo = percorso.read_text(encoding="utf-8")
    except OSError:
        return None
    try:
        dati = yaml.safe_load(grezzo)
    except yaml.YAMLError:
        dati = None
    if not isinstance(dati, dict):
        # Un file senza YAML valido non si scarta in silenzio: si usa il testo grezzo,
        # perché il valore di un errore è nel racconto, non nella struttura.
        dati = {}

    etichetta = ""
    trovata = INTESTAZIONE_ERR.search(grezzo)
    if trovata:
        etichetta = trovata.group(1).strip()
    if not etichetta:
        # Formato piu' recente: il titolo sta in un campo `titolo:` dello YAML, e il nome
        # del file e' il solo identificatore (`ERR-0094.yaml`, senza slug). Cinque voci
        # del 2026-11-25 sono cosi', e senza questo ripiego venivano scartate.
        etichetta = _testo(dati.get("titolo"))
    if not etichetta:
        # Ripiego: lo slug dal nome del file, `ERR-0007-lettore-sbagliato` -> «lettore sbagliato»
        etichetta = re.sub(r"^ERR-[\dA-Za-z]+-?", "", percorso.stem).replace("-", " ").strip()
    if not etichetta:
        # Penultimo ripiego: il primo commento del file, se dice qualcosa.
        # Due voci (ERR-0095, ERR-0108) hanno il titolo solo li'.
        for riga in grezzo.splitlines():
            riga = riga.strip()
            if not riga.startswith("#"):
                continue
            testo_riga = riga.lstrip("#").strip()
            if not testo_riga or testo_riga.lower().startswith("voce del registro"):
                continue
            if testo_riga.startswith("---"):
                continue
            etichetta = testo_riga
            break
    if not etichetta:
        # Ultimo ripiego: l'identificatore. Una voce senza etichetta si trova con
        # `cerca --parole`, che guarda dentro la risposta: perderla del tutto sarebbe peggio
        # di una voce dal nome brutto.
        etichetta = _testo(dati.get("id")) or percorso.stem
    if not etichetta:
        return None

    pezzi = []
    for campo, titolo in (("cosa_e_fallito", "Cosa è fallito"),
                          ("cosa_l_ha_risolto", "Cosa l'ha risolto"),
                          ("cosa_l_avrebbe_preso", "Cosa lo avrebbe preso")):
        valore = dati.get(campo)
        if isinstance(valore, list):
            valore = " ".join(str(v) for v in valore)
        testo = _testo(valore)
        if testo:
            pezzi.append(f"{titolo}: {testo}")
    if not pezzi:
        return None

    identificatore = _testo(dati.get("id")) or percorso.stem
    return {
        "domanda": etichetta,
        "risposta": "\n".join(pezzi) + f"\n\n({identificatore}, da {percorso.name})",
    }


def importa_errori(cartelle: list[Path]) -> tuple[int, int, int, int, int]:
    """Importa ogni `errori/ERR-*.yaml` trovato.

    Torna (letti, nuovi, aggiornati, gia_presenti, scartati).

    ## Il caso che conta: lo stesso errore in due registri

    Misurato il 2026-11-25: 112 file, ma solo **103 etichette distinte**. Nove errori
    esistono sia nel registro del motore sia in quello di un progetto (Alfa), perche'
    il progetto e' stato copiato portandosi dietro le sue cicatrici. Sovrascrivere in
    silenzio darebbe 112 file letti e 103 voci senza dire perche' — e chi legge penserebbe
    a un difetto dell'importazione. Qui i doppioni **si contano e si dichiarano**.
    """
    letti = nuovi = aggiornati = presenti = scartati = 0
    for cartella in cartelle:
        if not cartella.is_dir():
            continue
        for percorso in sorted(cartella.glob("ERR-*.yaml")):
            letti += 1
            voce = leggi_errore(percorso)
            if voce is None:
                scartati += 1
                continue
            chiave = chiave_di(voce["domanda"])
            dati = leggi()
            esistente = dati["voci"].get(chiave)
            if esistente is None:
                dati["voci"][chiave] = {
                    "domanda": voce["domanda"],
                    "risposta": voce["risposta"],
                    "creato": adesso(),
                    "usi": 0,
                    "ultimo_uso": None,
                }
                nuovi += 1
            elif esistente["risposta"] == voce["risposta"]:
                # Stesso insegnamento, stessa forma: e' un doppione fra registri.
                presenti += 1
                continue
            else:
                esistente["risposta"] = voce["risposta"]
                esistente["aggiornato"] = adesso()
                aggiornati += 1
            scrivi(dati)
    return letti, nuovi, aggiornati, presenti, scartati


def cartelle_errori_predefinite() -> list[Path]:
    """Dove stanno i registri errori: il motore, e i progetti spostati se ci sono."""
    cartelle = [RADICE / "errori"]
    progetti = Path.home() / "Progetti"
    if progetti.is_dir():
        cartelle.extend(sorted(progetti.glob("*/governance/errori")))
    return cartelle


# ----------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    analizzatore = argparse.ArgumentParser(
        description="Cerca nei registri prima di chiamare il modello (DEC-0144).",
        epilog="Esiti: 0 trovata · 1 non trovata · 2 errore d'uso.",
    )
    sotto = analizzatore.add_subparsers(dest="comando", required=True)

    p_cerca = sotto.add_parser("cerca", help="cerca una domanda")
    p_cerca.add_argument("domanda")
    p_cerca.add_argument("--simile", type=float, default=None, metavar="0..1",
                         help="accetta una voce vicina sopra questa soglia")
    p_cerca.add_argument("--parole", action="store_true",
                         help="cerca le parole dentro domanda E risposta, non l'identica")
    p_cerca.add_argument("--json", action="store_true")

    p_importa = sotto.add_parser(
        "importa", help="importa i registri errori (motore + progetti spostati)")
    p_importa.add_argument("--cartella", action="append", default=None,
                           help="cartella errori in piu' (ripetibile)")

    p_impara = sotto.add_parser("impara", help="salva domanda e risposta")
    p_impara.add_argument("domanda")
    p_impara.add_argument("risposta")

    sotto.add_parser("stat", help="quante voci e quanti utilizzi")
    sotto.add_parser("elenca", help="elenca le voci")

    p_dimentica = sotto.add_parser("dimentica", help="togli una voce")
    p_dimentica.add_argument("domanda")

    argomenti = analizzatore.parse_args(argv)

    try:
        if argomenti.comando == "cerca":
            soglia = argomenti.simile
            if soglia is not None and not (0.0 <= soglia <= 1.0):
                print("  --simile vuole un numero fra 0 e 1", file=sys.stderr)
                return 2
            if argomenti.parole:
                trovate = cerca_parole(argomenti.domanda)
                if not trovate:
                    return 1
                for indice, voce in enumerate(trovate, 1):
                    print(f"--- {indice}. {voce['domanda']}")
                    print(voce["risposta"])
                    print()
                return 0
            voce = cerca(argomenti.domanda, soglia)
            if voce is None:
                if argomenti.json:
                    print(json.dumps({"trovata": False}, ensure_ascii=False))
                return 1
            if argomenti.json:
                print(json.dumps({"trovata": True, **voce}, ensure_ascii=False))
            else:
                print(voce["risposta"])
                if "somiglianza" in voce:
                    print(f"\n(voce simile, {voce['somiglianza']:.0%} — non identica)",
                          file=sys.stderr)
            return 0

        if argomenti.comando == "impara":
            voce = impara(argomenti.domanda, argomenti.risposta)
            print(f"  salvata: {voce['domanda'][:70]}")
            return 0

        if argomenti.comando == "importa":
            cartelle = ([Path(c) for c in argomenti.cartella]
                        if argomenti.cartella else cartelle_errori_predefinite())
            letti, nuovi, aggiornati, presenti, scartati = importa_errori(cartelle)
            print(f"  cartelle lette:        {len(cartelle)}")
            print(f"  file trovati:          {letti}")
            print(f"  voci nuove:            {nuovi}")
            print(f"  aggiornate:            {aggiornati}")
            print(f"  doppioni fra registri: {presenti}  (stesso errore in due registri)")
            print(f"  scartati:              {scartati}")
            return 0 if (nuovi or aggiornati) else 1

        if argomenti.comando == "stat":
            dati = stat()
            print(f"  voci:            {dati['voci']}")
            print(f"  usi totali:      {dati['usi_totali']}")
            print(f"  voci mai usate:  {dati['voci_mai_usate']}")
            print(f"  chiamate evitate:{dati['risparmi']}")
            print(f"  archivio:        {dati['archivio']} "
                  f"({'presente' if dati['esiste'] else 'non ancora creato'})")
            return 0

        if argomenti.comando == "elenca":
            dati = leggi()
            if not dati["voci"]:
                print("  (archivio vuoto)")
                return 0
            for chiave, voce in sorted(dati["voci"].items(), key=lambda kv: -int(kv[1].get("usi", 0))):
                print(f"  {int(voce.get('usi', 0)):4} usi  {voce['domanda'][:80]}")
            return 0

        if argomenti.comando == "dimentica":
            if dimentica(argomenti.domanda):
                print("  tolta")
                return 0
            print("  non c'era", file=sys.stderr)
            return 1

    except ErroreArchivio as e:
        print(f"  ERRORE: {e}", file=sys.stderr)
        return 2
    except ValueError as e:
        print(f"  ERRORE: {e}", file=sys.stderr)
        return 2

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
