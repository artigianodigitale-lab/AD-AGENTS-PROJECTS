#!/usr/bin/env python3
"""Il banco della memoria deve misurare cinque termini fissi e rifiutare giri invalidi (ENG-080)."""

from __future__ import annotations

import contextlib
import io
import json
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE / "tools"))

import memoria_bench as banco  # noqa: E402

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


def esegui(*argomenti: str) -> tuple[int, str, str]:
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        try:
            codice = banco.main(list(argomenti))
        except SystemExit as uscita:
            codice = uscita.code if isinstance(uscita.code, int) else 2
    return codice, stdout.getvalue(), stderr.getvalue()


def main() -> int:
    check("cinque termini fissi e diversi", len(banco.TERMINI) == 5 and len(set(banco.TERMINI)) == 5, str(banco.TERMINI))

    dato = banco.banco(1)
    check("schema 1, giri 1, cinque prove", dato["schema"] == 1 and dato["giri"] == 1 and len(dato["prove"]) == 5, str(dato)[:200])
    check(
        "le prove sono i cinque termini in ordine",
        [p["termine"] for p in dato["prove"]] == list(banco.TERMINI),
        str([p["termine"] for p in dato["prove"]]),
    )
    check(
        "ogni prova dichiara ms, risultati, file letti e token stimati",
        all(
            p["ms_medio"] >= 0
            and p["risultati"] >= 0
            and p["file_letti"] >= 0
            and p["token_stimati"] >= 0
            for p in dato["prove"]
        ),
        str(dato["prove"]),
    )
    check(
        "ms_totale e' la somma dei ms medi",
        dato["ms_totale"] == round(sum(p["ms_medio"] for p in dato["prove"]), 2),
        str(dato["ms_totale"]),
    )

    codice, stdout, _ = esegui("--giri", "1", "--json")
    try:
        via_cli = json.loads(stdout)
    except ValueError:
        via_cli = {}
    check(
        "CLI --giri 1 --json: schema 1 e cinque prove",
        codice == 0 and via_cli.get("schema") == 1 and len(via_cli.get("prove", [])) == 5,
        stdout[:200],
    )
    codice, stdout, _ = esegui("--giri", "1")
    check("CLI testo: elenca i termini e il totale", codice == 0 and "contratto" in stdout and "totale:" in stdout, stdout[:200])
    codice, _, stderr = esegui("--giri", "0")
    check("--giri 0 -> exit 2", codice == 2 and "almeno 1" in stderr, stderr)
    codice, _, _ = esegui("--giri", "-3")
    check("--giri negativo -> exit 2", codice == 2, str(codice))
    try:
        banco.banco(0)
        sollevato = False
    except ValueError:
        sollevato = True
    check("banco(0) solleva ValueError", sollevato)

    if FALLITI:
        print(f"\nFALLITO: {len(FALLITI)} controlli su {CONTROLLI} — {', '.join(FALLITI)}")
        return 1
    print(f"\nPASS: {CONTROLLI} controlli")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
