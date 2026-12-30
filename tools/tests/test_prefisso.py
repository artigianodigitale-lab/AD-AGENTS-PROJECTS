#!/usr/bin/env python3
"""Il costo del prefisso: le due guardie devono mordere (GOV-018, punto A/B).

Un controllo che non e' mai stato visto fallire non e' un controllo. Questo prova le due
guardie di `tools/prefisso.py` sui casi che devono farle scattare, su una cartella
temporanea: non tocca il motore vero.

  A — oltre la soglia di byte, il controllo fallisce e dice quanto costa
  B — una data con l'ora in testa fallisce; la stessa data in fondo passa

Si esegue dalla radice:
    python3 tools/tests/test_prefisso.py
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE / "tools"))

import prefisso  # noqa: E402

FALLITI: list[str] = []


def check(etichetta: str, condizione: bool, dettaglio: str = "") -> None:
    if condizione:
        print(f"  ok   {etichetta}")
    else:
        print(f"  NO   {etichetta}  {dettaglio}")
        FALLITI.append(etichetta)


class Finta:
    """Un `.brain/` finto in una cartella temporanea: il motore vero non si tocca."""

    def __init__(self, testo: str, skill_kb: int = 0) -> None:
        self.base = Path(tempfile.mkdtemp())
        (self.base / ".brain" / "skills").mkdir(parents=True)
        (self.base / ".brain" / "COSTITUZIONE.md").write_text(testo, encoding="utf-8")
        if skill_kb:
            for numero in range(skill_kb):
                cartella = self.base / ".brain" / "skills" / f"s{numero}"
                cartella.mkdir()
                (cartella / "SKILL.md").write_text("x" * 1024, encoding="utf-8")
        self._prima_c = prefisso.COSTITUZIONE
        self._prima_s = prefisso.SKILLS
        prefisso.COSTITUZIONE = self.base / ".brain" / "COSTITUZIONE.md"
        prefisso.SKILLS = self.base / ".brain" / "skills"

    def chiudi(self) -> None:
        prefisso.COSTITUZIONE = self._prima_c
        prefisso.SKILLS = self._prima_s
        shutil.rmtree(self.base, ignore_errors=True)


def test_sotto_le_guardie() -> None:
    """Un prefisso piccolo e pulito passa: la guardia non accusa chi sta bene."""
    print("\nun prefisso piccolo e pulito")
    finta = Finta("# Costituzione\n\nRegole brevi.\n")
    try:
        problemi, numeri = prefisso.controlli()
        check("nessun problema", not problemi, str(problemi))
        check("i byte si misurano", numeri["costituzione"] > 0, str(numeri))
    finally:
        finta.chiudi()


def test_oltre_la_soglia() -> None:
    """A — oltre la soglia di byte, la guardia scatta e dice quanto costa."""
    print("\nA — un prefisso troppo grande")
    finta = Finta("# Costituzione\n\n" + ("parola " * 20000) + "\n")
    try:
        problemi, numeri = prefisso.controlli()
        check("la guardia scatta", bool(problemi), "nessun problema: la soglia non morde")
        check(
            "il messaggio dice quanto costa",
            any("token" in p for p in problemi),
            str(problemi)[:120],
        )
        check("e cita AGENTS.md", any("AGENTS.md" in p for p in problemi), str(problemi)[:120])
    finally:
        finta.chiudi()


def test_le_skill_non_pesano() -> None:
    """Le skill **non** consumano il budget delle istruzioni: sono un altro plugin.

    Il test diceva l'opposto, e sbagliava: sommava al totale i file delle skill, che DSH non
    carica a ogni sessione (sono `dsh-skill`, con il corpo a chiamata). Il risultato era un
    «87 KB» che faceva spavento su un budget di 64, e una guardia sul totale che non
    corrispondeva a niente di reale. Ora una costituzione piccola resta verde **anche con
    cento skill**, e i due numeri si leggono separati.
    """
    print("\nle skill non consumano il budget")
    finta = Finta("# Costituzione\n\nRegole.\n", skill_kb=110)
    try:
        problemi, numeri = prefisso.controlli()
        check("con 110 skill la costituzione piccola resta verde", not problemi, str(problemi))
        check("le skill si contano a parte", numeri["file_skill"] == 110, str(numeri["file_skill"]))
        check("e non entrano nel numero della costituzione",
              numeri["costituzione"] < 1024, str(numeri["costituzione"]))
    finally:
        finta.chiudi()


def test_la_soglia_e_quella_vera() -> None:
    """La guardia e' il budget di DSH (65.536), non un numero tondo scelto a mano.

    Prima erano 48 KB: il verde scattava **16 KB dopo** il tetto vero, quindi lo strumento
    diceva «ok» mentre DSH stava gia' truncando la costituzione.
    """
    print("\nla soglia e' il budget vero")
    check("la costante e' 65.536", prefisso.BUDGET_ISTRUZIONI == 65536,
          str(prefisso.BUDGET_ISTRUZIONI))
    check("l'avviso e' ai tre quarti", prefisso.AVVISO_ISTRUZIONI == 49152,
          str(prefisso.AVVISO_ISTRUZIONI))

    # appena sopra il tetto: rosso
    troppo = Finta("x" * (prefisso.BUDGET_ISTRUZIONI + 500), skill_kb=0)
    try:
        problemi, _ = prefisso.controlli()
        check("sopra il budget e' un problema", bool(problemi), str(problemi)[:120])
        check("e il messaggio nomina il budget",
              any("65536" in p for p in problemi), str(problemi)[:160])
    finally:
        troppo.chiudi()

    # fra i tre quarti e il tetto: avviso, non silenzio
    avviso = Finta("x" * (prefisso.AVVISO_ISTRUZIONI + 500), skill_kb=0)
    try:
        problemi, _ = prefisso.controlli()
        check("fra i tre quarti e il tetto avvisa", bool(problemi), str(problemi)[:120])
        check("e dice che non e' ancora un errore",
              any("Non e' un errore" in p for p in problemi), str(problemi)[:160])
    finally:
        avviso.chiudi()


def test_dinamico_in_testa() -> None:
    """B — una data con l'ora in testa rompe il prefisso cachabile."""
    print("\nB — testo dinamico in testa")
    testo = "# Costituzione\n\nSessione avviata 2026-11-06T08:30:00, tutto pronto.\n"
    finta = Finta(testo)
    try:
        problemi, _ = prefisso.controlli()
        check("la guardia scatta", bool(problemi), "nessun problema: la guardia non morde")
        check(
            "il messaggio spiega perche'",
            any("cach" in p.lower() or "prefisso" in p for p in problemi),
            str(problemi)[:120],
        )
    finally:
        finta.chiudi()


def test_dinamico_in_fondo_passa() -> None:
    """B — la stessa data in fondo NON rompe il prefisso: e' la posizione che conta."""
    print("\nB — la stessa data in fondo passa")
    righe = ["# Costituzione", "", "Regole."] + [f"riga {n}" for n in range(500)]
    righe.append("Sessione avviata 2026-11-06T08:30:00.")
    finta = Finta("\n".join(righe) + "\n")
    try:
        problemi, _ = prefisso.controlli()
        check("in fondo non accusa", not problemi, str(problemi)[:150])
    finally:
        finta.chiudi()


def test_citazione_storica_ammessa() -> None:
    """Una data raccontata in testa e' storia, non stato corrente: non deve accusare."""
    print("\nuna citazione storica in testa")
    testo = "# Costituzione\n\nIl 2026-10-11 ho verificato che una cartella senza numero passava.\n"
    finta = Finta(testo)
    try:
        problemi, _ = prefisso.controlli()
        check("la storia non accusa", not problemi, str(problemi)[:150])
    finally:
        finta.chiudi()


def test_il_motore_vero_e_pulito() -> None:
    """Il motore vero, adesso, sta sotto le guardie."""
    print("\nil motore vero")
    problemi, numeri = prefisso.controlli()
    check("il motore e' sotto le guardie", not problemi, str(problemi)[:200])
    check("e i byte si leggono", numeri["totale"] > 1000, str(numeri))


def main() -> int:
    print("il costo del prefisso (GOV-018, punti A e B)")
    test_sotto_le_guardie()
    test_oltre_la_soglia()
    test_le_skill_non_pesano()
    test_la_soglia_e_quella_vera()
    test_dinamico_in_testa()
    test_dinamico_in_fondo_passa()
    test_citazione_storica_ammessa()
    test_il_motore_vero_e_pulito()
    print()
    if FALLITI:
        print(f"FALLITO — {len(FALLITI)} controlli: " + ", ".join(FALLITI))
        return 1
    print("PASS — la guardia e' il budget vero, e le skill non lo consumano")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
