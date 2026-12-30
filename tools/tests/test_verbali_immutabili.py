#!/usr/bin/env python3
"""I verbali sono immutabili, e la prova e' git (`ERR-0081`, `DEC-0121`).

Prima: il registro diceva «immutabili», nessuno lo controllava. Un verbale riscritto dopo il
commit cambiava la storia in silenzio. `verbali.py check` ora confronta ogni verbale con la
versione in `HEAD`: se differisce, e' un errore.

Si prova su un repository git finto, in `/tmp`.

    python3 tools/tests/test_verbali_immutabili.py
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE / "tools"))

import verbali  # noqa: E402

FALLITI: list[str] = []
PASSATI = 0

VERBALE = """# DEC-9001 — esempio per il test

```yaml
id: DEC-9001
stato: approvato
data: 2026-11-16
approver: CEO
```

## Problema

Un problema di prova, per esercitare la guardia sull'immutabilita'.

## Opzioni

1. **Non fare nulla** — costo zero.
2. **Fare** — fonte: https://example.com/documento, consultato il 2026-11-16.

## Evidenze

- una prova di prova.

## Conseguenze

- nessuna, e' un test.

## Data di revisione

2026-12-16

## Esito misurato

Da compilare alla data di revisione.
"""


def check(etichetta: str, condizione: bool, dettaglio: str = "") -> None:
    global PASSATI
    if condizione:
        print(f"  ok   {etichetta}")
        PASSATI += 1
    else:
        print(f"  NO   {etichetta}  {dettaglio}")
        FALLITI.append(etichetta)


def _git(base: Path, *argomenti: str) -> None:
    subprocess.run(
        ["git", *argomenti],
        cwd=base,
        check=True,
        capture_output=True,
        env={
            "GIT_AUTHOR_NAME": "test",
            "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "test",
            "GIT_COMMITTER_EMAIL": "test@example.com",
            "PATH": "/usr/bin:/bin",
        },
    )


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="ad-verbali-") as tmp:
        base = Path(tmp)
        cartella = base / "DECISIONI"
        cartella.mkdir()
        percorso = cartella / "DEC-9001-esempio.md"
        percorso.write_text(VERBALE, encoding="utf-8")
        _git(base, "init", "-q")
        _git(base, "add", "DECISIONI/DEC-9001-esempio.md")
        _git(base, "commit", "-q", "-m", "verbale di prova")

        errori, _ = verbali.problemi(base)
        check("verbale committato e non toccato: nessun errore di immutabilita'",
              not any("verbale modificato" in e for e in errori), str(errori)[:300])

        # Riscrittura dopo il commit: la regola deve mordere.
        percorso.write_text(VERBALE.replace("nessuna", "una"), encoding="utf-8")
        errori, _ = verbali.problemi(base)
        check("verbale modificato dopo il commit: ERRORE",
              any("verbale modificato" in e for e in errori), str(errori)[:300])
        check("il messaggio cita ERR-0081", any("ERR-0081" in e for e in errori), str(errori)[:300])

        # Un verbale nuovo, non ancora committato, non ha una storia da difendere.
        nuovo = cartella / "DEC-9002-nuovo.md"
        nuovo.write_text(VERBALE.replace("DEC-9001", "DEC-9002"), encoding="utf-8")
        errori, _ = verbali.problemi(base)
        check("verbale nuovo non committato: nessun errore di immutabilita'",
              not any("DEC-9002" in e and "verbale modificato" in e for e in errori),
              str(errori)[:300])

        # --- il verbale superato -------------------------------------------------
        #
        # `ENG-067`. Un verbale committato non si puo' modificare (`ERR-0081`), ma alla sua
        # data di revisione deve portare una misura. Su un documento gia' committato le due
        # regole chiedono l'impossibile: `DEC-0087` e' restato rosso dieci giorni senza che
        # esistesse un modo di diventare verde.
        #
        # L'esito vive nel **successore**. Si prova in negativo: senza successore l'errore
        # c'e' e deve restare; con il successore no, ma il controllo **dice** chi lo supera.
        scaduto = cartella / "DEC-9003-scaduto.md"
        scaduto.write_text(
            VERBALE.replace("DEC-9001", "DEC-9003")
            .replace("2026-12-16", "2026-11-01")
            .replace("Da compilare alla data di revisione.", ""),
            encoding="utf-8",
        )
        errori, _ = verbali.problemi(base)
        check("revisione scaduta senza successore: ERRORE",
              any("DEC-9003" in e and "revisione era il" in e for e in errori),
              str(errori)[:300])

        successore = cartella / "DEC-9004-successore.md"
        successore.write_text(
            VERBALE.replace("DEC-9001", "DEC-9004")
            .replace("data: 2026-11-16", "data: 2026-11-17")
            .replace("approver: CEO", "approver: CEO\nsupera: DEC-9003")
            .replace("Da compilare alla data di revisione.", "Misurato: il difetto non c'e' piu'."),
            encoding="utf-8",
        )
        errori, da_rivedere = verbali.problemi(base)
        check("con un successore, il verbale superato non e' piu' un errore",
              not any("DEC-9003" in e and "revisione era il" in e for e in errori),
              str(errori)[:300])
        check("e il controllo dice chi lo supera",
              any("DEC-9003" in r and "DEC-9004" in r for r in da_rivedere),
              str(da_rivedere)[:300])
        check("il successore non eredita l'errore del superato",
              not any("DEC-9004" in e and "revisione era il" in e for e in errori),
              str(errori)[:300])

        # --- i due finti successori ----------------------------------------------
        #
        # Trovati dalla revisione indipendente di `ENG-067`: la mappa guardava il legame ma
        # non la direzione. Due modi di spegnere il controllo senza aver risolto niente.
        auto = cartella / "DEC-9005-auto.md"
        auto.write_text(
            VERBALE.replace("DEC-9001", "DEC-9005")
            .replace("2026-12-16", "2026-11-01")
            .replace("approver: CEO", "approver: CEO\nsupera: DEC-9005")
            .replace("Da compilare alla data di revisione.", ""),
            encoding="utf-8",
        )
        errori, _ = verbali.problemi(base)
        check("un verbale che supera SE STESSO resta un errore",
              any("DEC-9005" in e and "revisione era il" in e for e in errori),
              str(errori)[:300])

        vecchio = cartella / "DEC-9006-vecchio.md"
        vecchio.write_text(
            VERBALE.replace("DEC-9001", "DEC-9006")
            .replace("data: 2026-11-16", "data: 2020-01-01")
            .replace("approver: CEO", "approver: CEO\nsupera: DEC-9005")
            .replace("Da compilare alla data di revisione.", "Misurato: finto."),
            encoding="utf-8",
        )
        errori, _ = verbali.problemi(base)
        check("un successore piu' VECCHIO non supera niente",
              any("DEC-9005" in e and "revisione era il" in e for e in errori),
              str(errori)[:300])

        # --- date confrontate come date, non come stringhe -----------------------
        #
        # Secondo giro di revisione. `"2026-5-05" > "2026-10-01"` e' vero per un calcolatore
        # e falso per un calendario: con una data a una cifra la guardia non scattava, e un
        # successore piu' vecchio spegneva ancora il controllo.
        sporco = cartella / "DEC-9007-sporco.md"
        sporco.write_text(
            VERBALE.replace("DEC-9001", "DEC-9007")
            .replace("2026-12-16", "2026-11-01")
            .replace("Da compilare alla data di revisione.", ""),
            encoding="utf-8",
        )
        successore_sporco = cartella / "DEC-9008-sporco.md"
        successore_sporco.write_text(
            VERBALE.replace("DEC-9001", "DEC-9008")
            .replace("data: 2026-11-16", "data: 2026-5-05")
            .replace("approver: CEO", "approver: CEO\nsupera: DEC-9007"),
            encoding="utf-8",
        )
        errori, _ = verbali.problemi(base)
        check("una data a una cifra non fa passare un successore piu' vecchio",
              any("DEC-9007" in e and "revisione era il" in e for e in errori),
              str(errori)[:300])

        # --- chi eredita la domanda deve portare la risposta ---------------------
        #
        # Secondo giro. Se il vecchio e' rosso perche' gli manca la misura, e il nuovo non
        # ce l'ha, spostare l'errore sul nuovo non lo risolve: lo fa sparire.
        vuoto = cartella / "DEC-9009-vuoto.md"
        vuoto.write_text(
            VERBALE.replace("DEC-9001", "DEC-9009")
            .replace("2026-12-16", "2026-11-01")
            .replace("Da compilare alla data di revisione.", ""),
            encoding="utf-8",
        )
        successore_vuoto = cartella / "DEC-9010-vuoto.md"
        successore_vuoto.write_text(
            VERBALE.replace("DEC-9001", "DEC-9010")
            .replace("data: 2026-11-16", "data: 2026-11-20")
            .replace("approver: CEO", "approver: CEO\nsupera: DEC-9009")
            .replace("2026-12-16", "2030-01-01")
            .replace("Da compilare alla data di revisione.", ""),
            encoding="utf-8",
        )
        errori, _ = verbali.problemi(base)
        check("un successore SENZA esito non spegne il controllo del superato",
              any("DEC-9009" in e and "revisione era il" in e for e in errori),
              str(errori)[:300])

        # --- la catena -----------------------------------------------------------
        #
        # Il test provava solo un anello; la catena la provava il revisore a mano, in /tmp.
        # Se la catena si rompe, `DEC-0087` torna rosso senza che nessuno lo veda.
        inizio = cartella / "DEC-9020-catena-a.md"
        inizio.write_text(
            VERBALE.replace("DEC-9001", "DEC-9020")
            .replace("data: 2026-11-16", "data: 2026-11-01")
            .replace("2026-12-16", "2026-11-01")
            .replace("Da compilare alla data di revisione.", ""),
            encoding="utf-8",
        )
        mezzo = cartella / "DEC-9021-catena-b.md"
        mezzo.write_text(
            VERBALE.replace("DEC-9001", "DEC-9021")
            .replace("data: 2026-11-16", "data: 2026-11-05")
            .replace("approver: CEO", "approver: CEO\nsupera: DEC-9020"),
            encoding="utf-8",
        )
        fine = cartella / "DEC-9022-catena-c.md"
        fine.write_text(
            VERBALE.replace("DEC-9001", "DEC-9022")
            .replace("data: 2026-11-16", "data: 2026-11-10")
            .replace("approver: CEO", "approver: CEO\nsupera: DEC-9021"),
            encoding="utf-8",
        )
        errori, da_rivedere = verbali.problemi(base)
        check("nella catena A->B->C, A e B sono coperti",
              not any("DEC-9020" in e or "DEC-9021" in e for e in errori if "revisione" in e),
              str(errori)[:300])
        check("e la catena si vede nel «da rivedere»",
              any("DEC-9020" in r and "DEC-9021" in r for r in da_rivedere),
              str(da_rivedere)[:300])

    print()
    print(f"  {PASSATI} controlli passati")
    if FALLITI:
        print(f"FALLITI: {len(FALLITI)}")
        return 1
    print("PASS — un verbale riscritto non passa piu' in silenzio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
