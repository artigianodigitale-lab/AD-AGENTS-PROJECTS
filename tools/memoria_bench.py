#!/usr/bin/env python3
"""Il banco di prova della memoria: quanto costa cercare, senza stimare.

    python3 tools/memoria_bench.py [--giri N] [--json]

Perche' esiste. `tools/memoria.py` cerca nei registri con una ricerca lessicale
deterministica e dichiara quanti file e byte legge e quanti token stimati usa.
Questo banco fisso di cinque termini ripete la ricerca N giri e misura i millisecondi
medî, i risultati e i token stimati: serve a vedere se il recupero peggiora. Non e'
una soglia: e' una fotografia (i tempi dipendono dalla macchina).

Uscita:
    0  fatto
    2  --giri minore di 1, argomenti sbagliati
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import memoria  # noqa: E402

#: I cinque termini fissi: sempre questi, cosi' due giri si confrontano.
TERMINI = ("contratto", "gate", "evidenza", "cache", "esca")


def banco(giri: int = 3) -> dict:
    if giri < 1:
        raise ValueError("giri deve essere almeno 1")
    prove = []
    for termine in TERMINI:
        ultimo: dict = {}
        inizio = time.perf_counter()
        for _ in range(giri):
            ultimo = memoria.cerca(termine, k=3)
        ms = (time.perf_counter() - inizio) * 1000 / giri
        costo = ultimo.get("costo") if isinstance(ultimo.get("costo"), dict) else {}
        prove.append(
            {
                "termine": termine,
                "ms_medio": round(ms, 2),
                "risultati": len(ultimo.get("risultati", [])),
                "file_letti": int(costo.get("file_letti", 0)),
                "token_stimati": int(costo.get("token_stimati", 0)),
            }
        )
    return {
        "schema": 1,
        "giri": giri,
        "prove": prove,
        "ms_totale": round(sum(p["ms_medio"] for p in prove), 2),
    }


def main(argv: list[str] | None = None) -> int:
    argomenti = argv if argv is not None else sys.argv[1:]
    parser = argparse.ArgumentParser(
        prog="memoria_bench.py", description="Il banco di prova della memoria"
    )
    parser.add_argument("--giri", type=int, default=3, help="quante volte per termine (>=1)")
    parser.add_argument("--json", action="store_true", help="uscita JSON")
    try:
        args = parser.parse_args(argomenti)
    except SystemExit as uscita:
        return int(uscita.code) if isinstance(uscita.code, int) else 2
    if args.giri < 1:
        print("memoria_bench: --giri deve essere almeno 1", file=sys.stderr)
        return 2

    risultato = banco(args.giri)
    if args.json:
        print(json.dumps(risultato, ensure_ascii=False, indent=2))
        return 0
    for prova in risultato["prove"]:
        print(
            f"{prova['termine']:12} {prova['ms_medio']:8.2f} ms  {prova['risultati']} risultati  "
            f"file={prova['file_letti']}  ~{prova['token_stimati']} token"
        )
    print(
        f"totale: {risultato['ms_totale']:.2f} ms in media per giro "
        f"({risultato['giri']} giri per termine)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
