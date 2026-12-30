#!/usr/bin/env python3
"""`rinnova.py`: dice il vero su cosa si e' mosso? (`DEC-0148`, `ENG-069`).

Il valore dello strumento sta in una cosa sola: **non mentire**. Un comando che dice «niente
di nuovo» quando non riesce a leggere sarebbe peggio di nessun comando, perche' il silenzio
lo si nota e il verde no.

Si prova su una radice finta in /tmp: nessun file del motore viene toccato.

    python3 tools/tests/test_rinnova.py
"""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import time
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

RADICE_VERA = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE_VERA / "tools"))

import rinnova  # noqa: E402

FALLITI: list[str] = []
PASSATI = 0


def check(etichetta: str, condizione: bool, dettaglio: str = "") -> None:
    global PASSATI
    if condizione:
        print(f"  ok   {etichetta}")
        PASSATI += 1
    else:
        print(f"  NO   {etichetta}  {dettaglio}")
        FALLITI.append(etichetta)


class Mondo:
    """Una radice finta con la forma minima che `rinnova.py` legge."""

    def __init__(self, base: Path):
        self.base = base
        (base / ".brain" / "skills" / "ad-prova").mkdir(parents=True)
        (base / ".brain" / "COSTITUZIONE.md").write_text("costituzione\n", encoding="utf-8")
        (base / ".brain" / "APPROFONDIMENTI.md").write_text("approfondimenti\n", encoding="utf-8")
        (base / ".brain" / "skills" / "ad-prova" / "SKILL.md").write_text("skill\n", encoding="utf-8")
        for cartella in ("contratti", "approvazioni", "DECISIONI", "errori"):
            (base / cartella).mkdir()
            # `DECISIONI/` sono `.md`, gli altri `.yaml`: la prima versione del test usava
            # `.yaml` per tutti e **mascherava** il difetto vero (decisioni contate zero).
            # Un test che finge un albero diverso da quello reale non prova niente.
            estensione = ".md" if cartella == "DECISIONI" else ".yaml"
            (base / cartella / f"uno{estensione}").write_text("{}", encoding="utf-8")

    def tocca(self, rel: str, testo: str = "cambiato\n") -> None:
        percorso = self.base / rel
        percorso.write_text(testo, encoding="utf-8")
        # un filesystem veloce puo' dare lo stesso mtime: lo sposto avanti di un secondo
        avanti = time.time() + 2
        os.utime(percorso, (avanti, avanti))

    def aggiungi(self, rel: str) -> None:
        percorso = self.base / rel
        percorso.write_text("{}", encoding="utf-8")
        avanti = time.time() + 2
        os.utime(percorso, (avanti, avanti))

    def togli(self, rel: str) -> None:
        (self.base / rel).unlink(missing_ok=True)


def _cli(*argomenti: str) -> tuple[int, str, str]:
    fuori, errore = io.StringIO(), io.StringIO()
    with redirect_stdout(fuori), redirect_stderr(errore):
        codice = rinnova.main(list(argomenti))
    return codice, fuori.getvalue(), errore.getvalue()


def test_dalla_radice_finta(temporanea: Path) -> None:
    mondo = Mondo(temporanea / "motore")
    rinnova.RADICE = mondo.base
    rinnova.STATO = temporanea / "casa" / "rinnova.json"

    # --- primo giro: non c'e' un punto di riferimento ------------------------
    print("\nprimo giro: il punto si crea, e lo dice")
    codice, uscita, _ = _cli()
    check("esce 0", codice == 0, str(codice))
    check("dice di averlo registrato", "ho registrato" in uscita, uscita[:120])
    check("lo stato esiste", rinnova.STATO.is_file())

    # --- niente cambiato ----------------------------------------------------
    print("\nniente cambiato: lo dice")
    codice, uscita, _ = _cli()
    check("esce 0", codice == 0, str(codice))
    check("dice che non c'e' niente di nuovo", "niente di nuovo" in uscita, uscita[:120])

    # --- un file del livello sempre caricato toccato ------------------------
    print("\nun file da rileggere cambia")
    mondo.tocca(".brain/COSTITUZIONE.md")
    codice, uscita, _ = _cli()
    check("esce 1 (c'e' qualcosa)", codice == 1, str(codice))
    check("lo mette in «rileggere»", "RILEGGERE ADESSO" in uscita, uscita[:200])
    check("e nomina il file", "COSTITUZIONE.md" in uscita, uscita[:200])

    # --- un registro cresciuto ---------------------------------------------
    print("\nun registro cresciuto va in «sapere»")
    _cli("--segna")
    mondo.aggiungi("contratti/due.yaml")
    # e anche una DECISIONE, che e' `.md`: la prima versione contava `*.yaml` e non la vedeva
    mondo.aggiungi("DECISIONI/DEC-9001-nuova.md")
    codice, uscita, _ = _cli()
    check("esce 1", codice == 1, str(codice))
    check("lo mette in «sapere»", "SAPERE CHE ESISTE" in uscita, uscita[:200])
    check("e dice quanti erano prima", "+1" in uscita, uscita[:200])

    # --- una skill cancellata ----------------------------------------------
    print("\nuna skill cancellata si vede")
    _cli("--segna")
    mondo.togli(".brain/skills/ad-prova/SKILL.md")
    codice, uscita, _ = _cli()
    check("esce 1", codice == 1, str(codice))
    check("dice che e' cancellata", "skill cancellata" in uscita, uscita[:200])

    # --- --da con una data futura: niente e' cambiato DOPO il futuro ----------
    print("\n--da nel futuro: niente da rileggere")
    codice, uscita, _ = _cli("--da", "2099-01-01T00:00:00+01:00")
    check("esce 0", codice == 0, str(codice))
    check("e non elenca tutti i file", "RILEGGERE ADESSO" not in uscita, uscita[:200])
    check("e dice che i registri non sono confrontati",
          "i registri non si confrontano" in uscita, uscita[:200])

    # --- --da non sposta il punto ------------------------------------------
    print("\n--da non tocca il punto registrato")
    prima = rinnova.STATO.read_text(encoding="utf-8")
    _cli("--da", "2026-01-01T00:00:00+01:00")
    dopo = rinnova.STATO.read_text(encoding="utf-8")
    check("lo stato non e' cambiato", prima == dopo)

    codice, _, errore = _cli("--da", "non-una-data")
    check("una data illeggibile esce 2", codice == 2, str(codice))
    check("e lo dice", "non leggibile" in errore, errore[:120])

    # --- stato corrotto -----------------------------------------------------
    print("\nstato corrotto: si dichiara, non finge «niente di nuovo»")
    rinnova.STATO.write_text("{ questo non e' JSON", encoding="utf-8")
    codice, uscita, errore = _cli()
    check("esce 2", codice == 2, str(codice))
    check("lo dichiara", "ERRORE" in errore, errore[:160])
    check("e NON dice «niente di nuovo»", "niente di nuovo" not in uscita, uscita[:160])

    # --- la cartella di stato non e' scrivibile ----------------------------
    #
    # Difetto trovato dalla revisione: senza gestione, un `PermissionError` usciva come
    # traceback con exit 1 — cioe' come un difetto del codice, mentre e' un problema
    # d'ambiente. Deve uscire 2 e dirlo.
    print("\nla cartella di stato non e' scrivibile")
    casa_ro = temporanea / "casa-ro"
    (casa_ro / ".dsh").mkdir(parents=True)
    stato_prima = rinnova.STATO
    rinnova.STATO = casa_ro / ".dsh" / "rinnova.json"
    try:
        (casa_ro / ".dsh").chmod(0o500)
        try:
            codice, uscita, errore = _cli()
            check("esce 2", codice == 2, str(codice))
            check("lo dice, senza traceback", "ERRORE" in errore, errore[:160])
        finally:
            (casa_ro / ".dsh").chmod(0o700)
    finally:
        rinnova.STATO = stato_prima

    # --- --json -------------------------------------------------------------
    print("\n--json")
    _cli("--segna")
    codice, uscita, _ = _cli("--json")
    try:
        dati = json.loads(uscita)
        check("e' JSON valido", True)
        check("ha le due sezioni", "rileggere" in dati and "sapere" in dati, str(list(dati)))
    except json.JSONDecodeError:
        check("e' JSON valido", False, uscita[:120])


def main() -> int:
    print("rinnova.py: dice il vero su cosa si e' mosso? (DEC-0148, ENG-069)")
    with tempfile.TemporaryDirectory(prefix="rinnova-test-") as tmp:
        test_dalla_radice_finta(Path(tmp))
    print()
    print(f"  {PASSATI} controlli passati")
    if FALLITI:
        print(f"FALLITI: {len(FALLITI)} — " + ", ".join(FALLITI))
        return 1
    print("PASS — dice cosa si e' mosso, e ammette quando non lo sa")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
