#!/usr/bin/env python3
"""Engram: il lookup deterministico si comporta come promesso (`DEC-0144`, `ENG-064`).

Il valore di questo strumento sta in **quanto risparmia**, e il risparmio dipende da una
cosa sola: che la stessa domanda scritta in modo diverso trovi la stessa voce. Se la chiave
fosse il testo grezzo, «Come si chiude un gate?», «come si chiude un gate» e
«COME si chiude  un gate» sarebbero tre voci che non si trovano a vicenda — e l'archivio
diventerebbe un posto dove le cose si scrivono e non si leggono più.

Quindi il test che conta davvero non è «salva e ritrova»: è **«ritrova anche scritta
diversamente»**.

Si esegue dalla radice:
    python3 tools/tests/test_engram.py

Gira su una cache temporanea: **non tocca** `~/.dsh/engram/`.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE / "tools"))

import engram  # noqa: E402

FALLITI: list[str] = []


def check(etichetta: str, condizione: bool, dettaglio: str = "") -> None:
    if condizione:
        print(f"  ok   {etichetta}")
    else:
        print(f"  NO   {etichetta}  {dettaglio}")
        FALLITI.append(etichetta)


class CacheTemporanea:
    """Sposta l'archivio in una cartella usa-e-getta, e lo rimette a posto dopo."""

    def __enter__(self):
        self.cartella = tempfile.TemporaryDirectory(prefix="engram-test-")
        self._radice = engram.RADICE_CACHE
        self._archivio = engram.ARCHIVIO
        engram.RADICE_CACHE = Path(self.cartella.name)
        engram.ARCHIVIO = Path(self.cartella.name) / "engram.json"
        return self

    def __exit__(self, *_):
        engram.RADICE_CACHE = self._radice
        engram.ARCHIVIO = self._archivio
        self.cartella.cleanup()
        return False


def test_cerca_su_archivio_vuoto() -> None:
    """Su un archivio vuoto non si inventa niente: esce 1."""
    print("\ncerca su archivio vuoto")
    with CacheTemporanea():
        check("nessuna voce trovata", engram.cerca("una domanda qualsiasi") is None)


def test_impara_e_ritrova() -> None:
    """Salva, poi ritrova."""
    print("\nimpara e ritrova")
    with CacheTemporanea():
        engram.impara("come si chiude un gate?", "Con gate_kit close.")
        voce = engram.cerca("come si chiude un gate?")
        check("la voce c'è", voce is not None)
        check("la risposta è quella giusta",
              voce is not None and voce["risposta"] == "Con gate_kit close.",
              str(voce))


def test_ritrova_anche_scritta_diversamente() -> None:
    """Il test che conta: maiuscole, accenti, spazi doppi, punteggiatura.

    Se questo fallisce, lo strumento non risparmia niente: ogni variante sarebbe una voce
    nuova e nessuno la troverebbe.
    """
    print("\nritrova anche scritta diversamente")
    with CacheTemporanea():
        engram.impara("Perché il gate blocca?", "Perché nessun contract copre il percorso.")
        for variante in (
            "perché il gate blocca?",
            "PERCHE IL GATE BLOCCA",
            "  perche   il   gate   blocca  ",
            "Perché il gate blocca",
        ):
            voce = engram.cerca(variante)
            check(f"trovata come «{variante.strip()[:28]}»", voce is not None, variante)


def test_simile_trova_il_vicino_e_rifiuta_il_lontano() -> None:
    """La ricerca simile aiuta, ma non deve accoppiare cose diverse."""
    print("\nsimile: vicino sì, lontano no")
    with CacheTemporanea():
        engram.impara("come si chiude un gate", "Con gate_kit close.")
        vicina = engram.cerca("come si chiude il gate", 0.8)
        check("una variante vicina si trova", vicina is not None)
        check("e dichiara la somiglianza",
              vicina is not None and "somiglianza" in vicina)
        lontana = engram.cerca("quanto costa una casa a Milano", 0.8)
        check("una domanda diversa NON si trova", lontana is None,
              "accoppiare domande diverse è peggio di non rispondere")


def test_stat_conta() -> None:
    """`stat` è il numero con cui si misura il risparmio: se sbaglia, la metrica è finta."""
    print("\nstat conta giusto")
    with CacheTemporanea():
        engram.impara("domanda uno", "risposta uno")
        engram.impara("domanda due", "risposta due")
        engram.cerca("domanda uno")
        engram.cerca("domanda uno")
        dati = engram.stat()
        check("due voci", dati["voci"] == 2, str(dati))
        check("due utilizzi", dati["usi_totali"] == 2, str(dati))
        check("una mai usata", dati["voci_mai_usate"] == 1, str(dati))


def test_archivio_corrotto_non_viene_sovrascritto() -> None:
    """Un archivio rotto si dichiara, non si azzera.

    Il 2026-11-11 un registro corrotto è stato azzerato in silenzio da uno strumento che
    «riparava». Un danno dichiarato si ripara; un danno silenzioso no.
    """
    print("\narchivio corrotto: dichiarato, non sovrascritto")
    with CacheTemporanea():
        engram.RADICE_CACHE.mkdir(parents=True, exist_ok=True)
        engram.ARCHIVIO.write_text("{ questo non è JSON", encoding="utf-8")
        try:
            engram.cerca("qualcosa")
            check("solleva ErroreArchivio", False, "non ha sollevato niente")
        except engram.ErroreArchivio:
            check("solleva ErroreArchivio", True)
        check("il file corrotto è ancora lì, intatto",
              engram.ARCHIVIO.read_text(encoding="utf-8") == "{ questo non è JSON")


def test_scrittura_atomica_non_lascia_temporanei() -> None:
    """Dopo un salvataggio non restano file `.tmp` in giro."""
    print("\nscrittura atomica")
    with CacheTemporanea():
        engram.impara("una domanda", "una risposta")
        rimasti = [p.name for p in engram.RADICE_CACHE.iterdir() if p.suffix == ".tmp"]
        check("nessun file temporaneo rimasto", not rimasti, str(rimasti))
        dati = json.loads(engram.ARCHIVIO.read_text(encoding="utf-8"))
        check("il JSON è valido", "voci" in dati)


def test_dimentica() -> None:
    """Togliere una voce la toglie davvero."""
    print("\ndimentica")
    with CacheTemporanea():
        engram.impara("da togliere", "risposta")
        check("prima c'è", engram.cerca("da togliere") is not None)
        check("dimentica dice sì", engram.dimentica("da togliere"))
        check("dopo non c'è più", engram.cerca("da togliere") is None)
        check("dimenticare una cosa assente dice no", not engram.dimentica("mai esistita"))


def test_esiti_da_riga_di_comando() -> None:
    """Gli esiti dichiarati nel docstring: 0 trovata, 1 non trovata, 2 uso sbagliato."""
    print("\nesiti della riga di comando")
    with CacheTemporanea():
        comando = [sys.executable, str(RADICE / "tools" / "engram.py")]
        base = {"PATH": "/usr/bin:/bin"}
        # con HOME temporaneo la cache è isolata anche nel sottoprocesso
        import os
        ambiente = {**os.environ, "HOME": str(engram.RADICE_CACHE)}

        vuoto = subprocess.run(comando + ["cerca", "niente"], capture_output=True,
                               text=True, timeout=60, env=ambiente)
        check("archivio vuoto -> esce 1", vuoto.returncode == 1, str(vuoto.returncode))

        subprocess.run(comando + ["impara", "domanda", "risposta"], capture_output=True,
                       text=True, timeout=60, env=ambiente)
        trovata = subprocess.run(comando + ["cerca", "domanda"], capture_output=True,
                                 text=True, timeout=60, env=ambiente)
        check("dopo impara -> esce 0", trovata.returncode == 0, str(trovata.returncode))
        check("e stampa la risposta", "risposta" in trovata.stdout, trovata.stdout[:80])

        sbagliato = subprocess.run(comando + ["cerca", "--simile", "5", "x"],
                                   capture_output=True, text=True, timeout=60, env=ambiente)
        check("--simile fuori range -> esce 2", sbagliato.returncode == 2,
              str(sbagliato.returncode))


def test_importa_i_tre_formati_di_errore() -> None:
    """Il registro errori ha vissuto tre formati: l'importazione li deve leggere tutti.

    Misurato il 2026-11-25 sui 117 file veri: senza i ripieghi, **7 voci venivano scartate
    in silenzio** — e un errore che non si importa è una lezione che si ripaga.
    """
    print("\nimporta: i tre formati del registro errori")
    with CacheTemporanea():
        with tempfile.TemporaryDirectory(prefix="err-") as cartella:
            base = Path(cartella)
            # formato 1: titolo nel commento
            (base / "ERR-0001-orari-inventati.yaml").write_text(
                "# ERR-0001 — orari inventati\n\n"
                "id: ERR-0001\n"
                "cosa_e_fallito: orari nel futuro\n"
                "cosa_l_ha_risolto: confronto con mtime\n"
                "cosa_l_avrebbe_preso: un controllo\n", encoding="utf-8")
            # formato 2: titolo nel campo `titolo:`, nome del file senza slug
            (base / "ERR-0002.yaml").write_text(
                "id: ERR-0002\ntitolo: \"deploy senza permesso\"\n"
                "cosa_e_fallito: ho fatto deploy\n"
                "cosa_l_ha_risolto: niente\n"
                "cosa_l_avrebbe_preso: rileggere il contract\n", encoding="utf-8")
            # formato 3: nessun titolo, solo l'id
            (base / "ERR-0003.yaml").write_text(
                "# Voce del registro errori — ERR-0003.\n\nid: ERR-0003\n"
                "cosa_e_fallito: qualcosa\n"
                "cosa_l_ha_risolto: qualcos'altro\n", encoding="utf-8")
            letti, nuovi, _agg, _pres, scartati = engram.importa_errori([base])
            check("legge tutti e tre i file", letti == 3, str(letti))
            check("non ne scarta nessuno", scartati == 0, str(scartati))
            check("ne importa tre", nuovi == 3, str(nuovi))
            trovata = engram.cerca("orari inventati")
            check("il titolo dal commento funziona", trovata is not None)
            trovata2 = engram.cerca("deploy senza permesso")
            check("il titolo dal campo `titolo:` funziona", trovata2 is not None, "scartato")
            per_parole = engram.cerca_parole("qualcos'altro")
            check("la voce senza titolo si trova per parole", bool(per_parole),
                  "l'ultimo ripiego non ha funzionato")

            # doppione fra due registri: si conta, non si sovrascrive
            seconda = base / "secondo"
            seconda.mkdir()
            (seconda / "ERR-0001-orari-inventati.yaml").write_text(
                (base / "ERR-0001-orari-inventati.yaml").read_text(encoding="utf-8"),
                encoding="utf-8")
            _l, _n, _a, presenti, _s = engram.importa_errori([seconda])
            check("lo stesso errore in due registri si conta come doppione",
                  presenti == 1, str(presenti))


def main() -> int:
    print("Engram: il lookup deterministico (DEC-0144, ENG-064)")
    test_cerca_su_archivio_vuoto()
    test_impara_e_ritrova()
    test_ritrova_anche_scritta_diversamente()
    test_simile_trova_il_vicino_e_rifiuta_il_lontano()
    test_stat_conta()
    test_archivio_corrotto_non_viene_sovrascritto()
    test_scrittura_atomica_non_lascia_temporanei()
    test_dimentica()
    test_esiti_da_riga_di_comando()
    test_importa_i_tre_formati_di_errore()
    print()
    if FALLITI:
        print(f"FALLITO — {len(FALLITI)} controlli: " + ", ".join(FALLITI))
        return 1
    print("PASS — salva, ritrova anche scritta diversamente, e non azzera un archivio rotto")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
