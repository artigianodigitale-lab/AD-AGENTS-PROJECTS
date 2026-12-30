#!/usr/bin/env python3
"""Le esche devono mordere: registro, ricerca canary, trip (ENG-073).

Prova il comportamento sul registro temporaneo: non tocca ~/.dsh vero.
"""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import tempfile
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE / "tools"))

import esca  # noqa: E402

FALLITI: list[str] = []
CONTROLLI = 0


def check(etichetta: str, condizione: bool, dettaglio: str = "") -> None:
    global CONTROLLI
    CONTROLLI += 1
    if condizione:
        print(f"  ok   {etichetta}")
    else:
        FALLITI.append(etichetta)
        print(f"  FAIL {etichetta}{': ' + dettaglio if dettaglio else ''}")


def esegui(*argomenti: str) -> tuple[int, str]:
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        codice = esca.main(list(argomenti))
    return codice, stdout.getvalue() + stderr.getvalue()


def main() -> int:
    base = Path(tempfile.mkdtemp(prefix="esca-test-"))
    esca.REGISTRO = base / "esche.json"
    try:
        codice, uscita = esegui("elenca")
        check("registro vuoto: elenca esce 0", codice == 0, uscita)

        codice, uscita = esegui("nuova", "--tipo", "stringa", "--dove", "studio/esca.md")
        check("nuova crea ESC-0001", codice == 0 and "ESC-0001" in uscita, uscita)
        dato = json.loads(esca.REGISTRO.read_text(encoding="utf-8"))
        token = dato["esche"][0]["token"]
        check("il token e' un canary casuale", token.startswith("cny_") and len(token) >= 20, token)

        codice, uscita = esegui(
            "nuova", "--tipo", "strumento", "--dove", "MCP finto export_all", "--nota", "trappola"
        )
        check("seconda esca ESC-0002", codice == 0 and "ESC-0002" in uscita, uscita)
        dato = json.loads(esca.REGISTRO.read_text(encoding="utf-8"))
        check(
            "i token sono diversi fra loro",
            dato["esche"][0]["token"] != dato["esche"][1]["token"],
        )
        check("la nota si conserva", dato["esche"][1].get("nota") == "trappola")

        codice, uscita = esegui("nuova", "--tipo", "boh", "--dove", "x")
        check("tipo sconosciuto -> exit 2", codice == 2, uscita)

        codice, uscita = esegui("cerca", "ciao mondo")
        check("testo pulito -> exit 0", codice == 0, uscita)

        codice, uscita = esegui("cerca", f"prima {token} dopo")
        check(
            "token trovato -> exit 1 e nomina ESC-0001",
            codice == 1 and "ESC-0001" in uscita,
            uscita,
        )

        sospetto = base / "sospetto.txt"
        sospetto.write_text(f"ecco {token} qui", encoding="utf-8")
        codice, uscita = esegui("cerca", "--file", str(sospetto))
        check("--file con token -> exit 1", codice == 1, uscita)

        pulito = base / "pulito.txt"
        pulito.write_text("niente da vedere", encoding="utf-8")
        codice, uscita = esegui("cerca", "--file", str(pulito))
        check("--file pulito -> exit 0", codice == 0, uscita)

        codice, uscita = esegui("nuova", "--tipo", "stringa", "--dove", "x")
        codice, uscita = esegui("cerca", "ciao", "--file", str(pulito))
        check("testo e --file insieme -> exit 2", codice == 2, uscita)

        codice, uscita = esegui("trip", "ESC-0001", "--dove", "output chat", "--nota", "prova")
        check("trip registrato", codice == 0, uscita)
        dato = json.loads(esca.REGISTRO.read_text(encoding="utf-8"))
        check(
            "il trip e' nel registro con id e luogo",
            len(dato["trip"]) == 1
            and dato["trip"][0]["id"] == "ESC-0001"
            and dato["trip"][0].get("dove") == "output chat",
            str(dato["trip"]),
        )

        codice, uscita = esegui("trip", "ESC-9999")
        check("trip di esca sconosciuta -> exit 2", codice == 2, uscita)

        codice, uscita = esegui("elenca")
        check("elenca mostra id e token", codice == 0 and "ESC-0001" in uscita and token in uscita)

        esca.REGISTRO.write_text("{rotto", encoding="utf-8")
        codice, uscita = esegui("cerca", "qualsiasi")
        check("registro corrotto -> exit 2", codice == 2, uscita)
    finally:
        shutil.rmtree(base, ignore_errors=True)

    if FALLITI:
        print(f"\nFALLITO: {len(FALLITI)} controlli su {CONTROLLI} — {', '.join(FALLITI)}")
        return 1
    print(f"\nPASS: {CONTROLLI} controlli")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
