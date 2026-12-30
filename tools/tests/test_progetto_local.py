#!/usr/bin/env python3
"""`progetto_local.py`: genera la metà di stato, e non tocca quella scritta a mano.

Il rischio di uno strumento che scrive dentro un file di qualcun altro è uno solo: che
sovrascriva ciò che una persona ha scritto. Qui si prova soprattutto **quello**.

    python3 tools/tests/test_progetto_local.py
"""

from __future__ import annotations

import io
import shutil
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

RADICE_VERA = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE_VERA / "tools"))

import progetto_local as pl  # noqa: E402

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


def _verdetto(comando: str, progetto: str) -> tuple[int, str]:
    fuori, errore = io.StringIO(), io.StringIO()
    with redirect_stdout(fuori), redirect_stderr(errore):
        codice = pl.main([comando, progetto])
    return codice, fuori.getvalue()


def _progetto_finto(base: Path, contratti: list[tuple[str, str, str]], decisione: str = "") -> Path:
    """Un progetto con `governance/` e, se serve, una decisione nel registro finto."""
    progetto = base / "Progetti" / "99. Progetto Di Prova"
    (progetto / "governance" / "contratti" / "99-progetto-di-prova").mkdir(parents=True)
    (progetto / "Analisi-Prompt-Report" / "Milestone 1").mkdir(parents=True)
    (progetto / "Analisi-Prompt-Report" / "Milestone 2").mkdir(parents=True)
    for nome, stato, titolo in contratti:
        (progetto / "governance" / "contratti" / "99-progetto-di-prova" / f"{nome}.yaml").write_text(
            f'task_id: {nome}\nstatus: {stato}\ntitle: "{titolo}"\n', encoding="utf-8")
    registro = base / "motore" / "DECISIONI"
    registro.mkdir(parents=True, exist_ok=True)
    if decisione:
        (registro / "DEC-9001-prova.md").write_text(decisione, encoding="utf-8")
    (base / "motore" / "errori").mkdir(parents=True, exist_ok=True)
    return progetto


def main() -> int:
    print("progetto_local: genera lo stato, non tocca la parte scritta a mano")
    with tempfile.TemporaryDirectory(prefix="pl-test-") as tmp:
        base = Path(tmp)
        progetto = _progetto_finto(
            base,
            [("TST-001", "active", "un contratto attivo"), ("TST-002", "chiuso", "uno chiuso")],
            decisione="# DEC-9001 — una decisione che nomina TST-001\n",
        )
        pl.PROGETTI = base / "Progetti"
        pl.RADICE = base / "motore"
        nome = "99. Progetto Di Prova"

        # --- file assente: si crea con la testa da riempire --------------------
        print("\nfile assente")
        codice, uscita = _verdetto("render", nome)
        percorso = progetto / pl.NOME
        check("viene creato", percorso.is_file())
        check("esce 2 (assente: c'e' da scrivere la testa)", codice == 2, str(codice))
        check("la testa dice cosa scriverci", "Scrivi qui sopra" in percorso.read_text(encoding="utf-8"))
        check("ha i marcatori", pl.INIZIO in percorso.read_text(encoding="utf-8"))

        # --- il contenuto generato ---------------------------------------------
        print("\ncosa elenca")
        testo = percorso.read_text(encoding="utf-8")
        check("il contratto attivo c'e'", "TST-001" in testo)
        check("quello chiuso NON c'e'", "TST-002" not in testo, testo[-400:])
        check("la decisione c'e'", "DEC-9001" in testo)
        check("le tappe sono due", "2 milestone" in testo, testo[-300:])

        # --- idempotenza --------------------------------------------------------
        print("\nrender due volte")
        primo = percorso.read_text(encoding="utf-8")
        codice, _ = _verdetto("render", nome)
        check("esce 0 quando aggiorna", codice == 0, str(codice))
        check("il secondo render e' identico", percorso.read_text(encoding="utf-8") == primo)

        # --- la parte scritta a mano sopravvive --------------------------------
        print("\nla parte scritta a mano sopravvive")
        testo = percorso.read_text(encoding="utf-8")
        scritto = "# Le MIE regole\n\nQuesta riga non deve sparire mai.\n\n"
        percorso.write_text(scritto + testo, encoding="utf-8")
        _verdetto("render", nome)
        dopo = percorso.read_text(encoding="utf-8")
        check("la riga scritta a mano e' ancora la'", "Questa riga non deve sparire mai." in dopo)

        # --- indietro: un registro cambia --------------------------------------
        print("\nun registro cambia")
        (progetto / "governance" / "contratti" / "99-progetto-di-prova" / "TST-003.yaml").write_text(
            'task_id: TST-003\nstatus: active\ntitle: "nuovo"\n', encoding="utf-8")
        codice, uscita = _verdetto("check", nome)
        check("check dice indietro", "indietro" in uscita, uscita)
        check("ed esce 1", codice == 1, str(codice))
        _verdetto("render", nome)
        codice, uscita = _verdetto("check", nome)
        check("dopo il render torna aggiornato", "aggiornato" in uscita and codice == 0, uscita)

        # --- marcatori mancanti: NON si tocca ----------------------------------
        print("\nmarcatori mancanti")
        senza = progetto / "senza"
        senza.mkdir()
        bersaglio = senza / pl.NOME
        bersaglio.write_text("# scritto a mano, senza marcatori\n\nRiga sacra.\n", encoding="utf-8")
        originale = bersaglio.read_text(encoding="utf-8")
        pl.NOME_ORIGINALE = pl.NOME
        # puntiamo il file su questa cartella: si prova la funzione, non il percorso
        pl._cartella = lambda _n: senza  # type: ignore[assignment]
        codice, uscita = _verdetto("render", nome)
        pl._cartella = _cartella_vera  # type: ignore[assignment]
        check("esce 2", codice == 2, str(codice))
        check("dice che non l'ha toccato", "non l'ho toccato" in uscita, uscita)
        check("il file e' intatto", bersaglio.read_text(encoding="utf-8") == originale)

        # --- un contratto della macchina non cambia il prefisso ------------------
        #
        # Misurato il 2026-12-11: spostando un `ENG-…` nel registro del progetto (dove
        # `coherence.py` lo vuole, perche' scrive solo li') il prefisso della macchina entrava
        # nel filtro delle decisioni, e siccome `ENG-` compare in mezzo registro il blocco si
        # riempiva di decisioni che col progetto non c'entrano. 5 KB diventati 7,5.
        print("\nun contratto della macchina non cambia il prefisso")
        (progetto / "governance" / "contratti" / "99-progetto-di-prova" / "ENG-900.yaml").write_text(
            'task_id: ENG-900\nstatus: attivo\ntitle: "incarico della macchina"\n', encoding="utf-8")
        (base / "motore" / "DECISIONI" / "DEC-9100-macchina.md").write_text(
            "# DEC-9100 — una decisione che parla di ENG-900 e di nient'altro\n", encoding="utf-8")
        prefissi = pl._prefissi(pl._contratti(progetto))
        check("il prefisso del progetto resta TST", prefissi == {"TST"}, str(prefissi))
        _verdetto("render", nome)
        testo = percorso.read_text(encoding="utf-8")
        check("la decisione della macchina non entra", "DEC-9100" not in testo, testo[-400:])
        check("il contratto della macchina resta elencato", "ENG-900" in testo)

        # --- progetto inesistente ----------------------------------------------
        print("\nprogetto inesistente")
        codice, _ = _verdetto("check", "99. Non Esiste")
        check("esce 2", codice == 2, str(codice))

    print()
    print(f"  {PASSATI} controlli passati")
    if FALLITI:
        print(f"FALLITI: {len(FALLITI)} — " + ", ".join(FALLITI))
        return 1
    print("PASS — genera lo stato, e non tocca mai la parte scritta a mano")
    return 0


_cartella_vera = pl._cartella


if __name__ == "__main__":
    raise SystemExit(main())
