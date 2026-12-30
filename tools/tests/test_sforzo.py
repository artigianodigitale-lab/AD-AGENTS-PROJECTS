#!/usr/bin/env python3
"""Sforzo condizionale: la tabella dice il vero? (`DEC-0145`, `ENG-065`).

Il valore di questo strumento sta in due cose, e il test le prova entrambe:

1. **La tabella copre tutti i task type delle card.** Un tipo che le card autorizzano e che
   la tabella non conosce è una falla: quel task cadrebbe nel default, cioè nell'inerzia che
   lo strumento esiste per togliere.
2. **Un tipo sconosciuto non indovina.** Un `else: high` sarebbe la stessa inerzia scritta in
   codice, solo più difficile da vedere.

Si esegue dalla radice:
    python3 tools/tests/test_sforzo.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE / "tools"))

import sforzo  # noqa: E402

FALLITI: list[str] = []


def check(etichetta: str, condizione: bool, dettaglio: str = "") -> None:
    if condizione:
        print(f"  ok   {etichetta}")
    else:
        print(f"  NO   {etichetta}  {dettaglio}")
        FALLITI.append(etichetta)


class ConfigurazioneTemporanea:
    """Sposta il file di configurazione in una cartella usa-e-getta."""

    def __enter__(self):
        self.cartella = tempfile.TemporaryDirectory(prefix="sforzo-test-")
        self._originale = sforzo.CONFIGURAZIONE
        sforzo.CONFIGURAZIONE = Path(self.cartella.name) / "sforzo.json"
        return self

    def __exit__(self, *_):
        sforzo.CONFIGURAZIONE = self._originale
        self.cartella.cleanup()
        return False


def test_ogni_tipo_restituisce_un_livello_valido() -> None:
    """Nessuna riga della tabella può avere un livello che il modello non conosce."""
    print("\nogni tipo ha un livello valido")
    for tipo, (livello, perche) in sforzo.TABELLA.items():
        check(f"{tipo}: livello valido", livello in sforzo.LIVELLI, livello) if \
            livello not in sforzo.LIVELLI else None
    livelli_usati = {l for l, _ in sforzo.TABELLA.values()}
    check("la tabella usa almeno tre dei quattro livelli",
          len(livelli_usati) >= 3, str(sorted(livelli_usati)))
    check("ogni riga dichiara un perché",
          all(perche.strip() for _, perche in sforzo.TABELLA.values()))
    check("nessun tipo ha un livello fuori elenco",
          livelli_usati <= set(sforzo.LIVELLI), str(livelli_usati))


def test_tipo_sconosciuto_non_indovina() -> None:
    """Il difetto da evitare: un default tacito."""
    print("\ntipo sconosciuto: nessun ripiego")
    with ConfigurazioneTemporanea():
        check("restituisce None", sforzo.scegli("tipo_che_non_esiste") is None)


def test_la_configurazione_sovrascrive() -> None:
    """La politica è un dato: si cambia senza toccare il codice."""
    print("\nla configurazione sovrascrive la tabella")
    with ConfigurazioneTemporanea():
        predefinito, _ = sforzo.scegli("build")
        check("prima vale la predefinita", predefinito == "low", predefinito)
        sforzo.CONFIGURAZIONE.parent.mkdir(parents=True, exist_ok=True)
        sforzo.CONFIGURAZIONE.write_text(json.dumps({"build": "max"}), encoding="utf-8")
        dopo, perche = sforzo.scegli("build")
        check("dopo vale quella sovrascritta", dopo == "max", dopo)
        check("e il perché lo dice", "sforzo.json" in perche, perche)


def test_configurazione_corrotta_si_dichiara() -> None:
    """Una configurazione rotta non si ignora: altrimenti si applica la predefinita
    credendo di applicare la propria — il difetto silenzioso che lo strumento evita."""
    print("\nconfigurazione corrotta: dichiarata")
    with ConfigurazioneTemporanea():
        sforzo.CONFIGURAZIONE.parent.mkdir(parents=True, exist_ok=True)
        sforzo.CONFIGURAZIONE.write_text("{ non è JSON", encoding="utf-8")
        try:
            sforzo.scegli("build")
            check("solleva ErroreConfigurazione", False, "non ha sollevato niente")
        except sforzo.ErroreConfigurazione:
            check("solleva ErroreConfigurazione", True)

        sforzo.CONFIGURAZIONE.write_text(json.dumps({"build": "altissimo"}),
                                         encoding="utf-8")
        try:
            sforzo.scegli("build")
            check("rifiuta un livello inventato", False, "ha accettato 'altissimo'")
        except sforzo.ErroreConfigurazione:
            check("rifiuta un livello inventato", True)

        check("la tabella predefinita è intatta", "build" in sforzo.TABELLA)


def test_copertura_delle_card() -> None:
    """Il controllo che rende la tabella una difesa e non un elenco parziale."""
    print("\nla tabella copre i task type delle card")
    card = sforzo.tipi_delle_card()
    check("le card dichiarano dei task type", len(card) > 0, str(len(card)))
    mancanti, orfani = sforzo.copertura()
    check("nessun tipo delle card resta scoperto", not mancanti, str(sorted(mancanti)))
    check("nessun tipo nella tabella è inventato", not orfani, str(sorted(orfani)))


def test_esiti_da_riga_di_comando() -> None:
    """Gli esiti dichiarati: 0 trovato, 1 non trovato."""
    print("\nesiti della riga di comando")
    comando = [sys.executable, str(RADICE / "tools" / "sforzo.py")]
    trovato = subprocess.run(comando + ["scegli", "quality_verdict"],
                             capture_output=True, text=True, timeout=60)
    check("tipo noto -> esce 0", trovato.returncode == 0, str(trovato.returncode))
    check("e stampa il livello", trovato.stdout.strip() == "max", trovato.stdout.strip())

    ignoto = subprocess.run(comando + ["scegli", "tipo_che_non_esiste"],
                            capture_output=True, text=True, timeout=60)
    check("tipo ignoto -> esce 1", ignoto.returncode == 1, str(ignoto.returncode))
    check("e dice quanti tipi conosce", "conosce" in ignoto.stderr, ignoto.stderr[:80])

    copertura = subprocess.run(comando + ["copertura"],
                               capture_output=True, text=True, timeout=120)
    check("copertura -> esce 0", copertura.returncode == 0, str(copertura.returncode))


def main() -> int:
    print("Sforzo condizionale: la tabella dice il vero? (DEC-0145, ENG-065)")
    test_ogni_tipo_restituisce_un_livello_valido()
    test_tipo_sconosciuto_non_indovina()
    test_la_configurazione_sovrascrive()
    test_configurazione_corrotta_si_dichiara()
    test_copertura_delle_card()
    test_esiti_da_riga_di_comando()
    print()
    if FALLITI:
        print(f"FALLITO — {len(FALLITI)} controlli: " + ", ".join(FALLITI))
        return 1
    print("PASS — la tabella copre le card, e un tipo sconosciuto non indovina")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
