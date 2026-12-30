#!/usr/bin/env python3
"""Il consumo dei token deve leggere i log veri e dichiarare cosa non legge (ENG-076).

Prova con sessioni finte in una cartella temporanea: nessun log vero toccato.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE / "tools"))

import consumo  # noqa: E402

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
            codice = consumo.main(list(argomenti))
        except SystemExit as uscita:
            codice = int(uscita.code) if isinstance(uscita.code, int) else 2
    return codice, stdout.getvalue(), stderr.getvalue()


def sessione_jsonl(ident: str, creato: int, usi: list[tuple[int, int, int]], sporca: bool = False) -> str:
    righe = [json.dumps({"type": "session", "version": 4, "id": ident, "createdAt": creato, "cwd": "/x"})]
    for input_t, output_t, cache_t in usi:
        righe.append(
            json.dumps(
                {
                    "type": "assistant/message",
                    "data": {
                        "turn": 1,
                        "step": 1,
                        "usage": {
                            "inputTokens": input_t,
                            "outputTokens": output_t,
                            "cacheReadTokens": cache_t,
                        },
                    },
                }
            )
        )
    if sporca:
        righe.append(json.dumps({"type": "assistant/message", "data": {"turn": 1, "step": 2}}))
        righe.append("non json")
    return "\n".join(righe) + "\n"


def main() -> int:
    base = Path(tempfile.mkdtemp(prefix="consumo-test-"))
    vecchio_home = os.environ.get("DSH_HOME")
    try:
        sessioni = base / "sessions"
        s1 = sessioni / "progetto" / "sessione-1"
        s1.mkdir(parents=True)
        (s1 / "session.v4.jsonl").write_text(
            sessione_jsonl("session-aaa", 1797278200000, [(100, 10, 80), (50, 5, 10)], sporca=True),
            encoding="utf-8",
        )
        s2 = sessioni / "progetto" / "sessione-2"
        s2.mkdir(parents=True)
        (s2 / "session.v4.jsonl").write_text(
            sessione_jsonl("session-bbb", 1797278300000, [(200, 20, 0)]),
            encoding="utf-8",
        )

        lette, non_leggibili = consumo.elenca_sessioni(base)
        check("due sessioni lette, nessuna illeggibile", len(lette) == 2 and non_leggibili == 0, str(non_leggibili))
        check("ordine: la piu' recente per prima", lette and lette[0]["id"] == "session-bbb", str([s["id"] for s in lette]))

        aaa = next((s for s in lette if s["id"] == "session-aaa"), None)
        check(
            "session-aaa: input 150, output 15, cache 90",
            aaa is not None
            and aaa["inputTokens"] == 150
            and aaa["outputTokens"] == 15
            and aaa["cacheReadTokens"] == 90,
            str(aaa),
        )
        check(
            "session-aaa: quota cache 37.5%, 3 messaggi, 1 riga non valida",
            aaa is not None
            and aaa["quota_cache_pct"] == 37.5
            and aaa["messaggi"] == 3
            and aaa["righe_non_valide"] == 1,
            str(aaa),
        )

        sommario = consumo.totali(lette)
        check(
            "totali: 2 sessioni, 4 messaggi, 350/35/90, quota 20.5%",
            sommario["sessioni"] == 2
            and sommario["messaggi"] == 4
            and sommario["inputTokens"] == 350
            and sommario["outputTokens"] == 35
            and sommario["cacheReadTokens"] == 90
            and sommario["quota_cache_pct"] == 20.5,
            str(sommario),
        )

        os.environ["DSH_HOME"] = str(base)
        codice, stdout, _ = esegui("totali", "--json")
        try:
            dato = json.loads(stdout)
        except ValueError:
            dato = {}
        check(
            "CLI totali --json: schema 1 e totali giusti",
            codice == 0
            and dato.get("schema") == 1
            and dato.get("totale", {}).get("inputTokens") == 350
            and dato.get("totale", {}).get("quota_cache_pct") == 20.5
            and dato.get("non_leggibili") == 0,
            stdout,
        )

        codice, stdout, _ = esegui("sessioni", "--json", "--limite", "1")
        try:
            dato = json.loads(stdout)
        except ValueError:
            dato = {}
        check(
            "CLI sessioni --limite 1: una sola, la piu' recente",
            codice == 0
            and len(dato.get("sessioni", [])) == 1
            and dato["sessioni"][0]["id"] == "session-bbb",
            stdout,
        )

        codice, stdout, _ = esegui("sessioni")
        check(
            "CLI sessioni: dice id e quota",
            codice == 0 and "session-aaa" in stdout and "37.5%" in stdout,
            stdout,
        )

        if shutil.which("zstd"):
            sorgente = base / "compressa.jsonl"
            sorgente.write_text(
                sessione_jsonl("session-ccc", 1797278400000, [(10, 1, 5)]), encoding="utf-8"
            )
            s3 = sessioni / "progetto" / "sessione-3"
            s3.mkdir(parents=True)
            destinazione = s3 / "session.v4.jsonl.zstd"
            subprocess.run(
                ["zstd", "-q", "-f", str(sorgente), "-o", str(destinazione)],
                check=True,
            )
            lette, non_leggibili = consumo.elenca_sessioni(base)
            ccc = next((s for s in lette if s["id"] == "session-ccc"), None)
            check(
                "una sessione .zstd si legge (con zstdcat)",
                ccc is not None and ccc["inputTokens"] == 10 and ccc["cacheReadTokens"] == 5,
                str(ccc),
            )
        else:
            print("  skip zstd: nessun comando zstd")

        rotto = sessioni / "rotto"
        rotto.mkdir(parents=True)
        (rotto / "session.v4.jsonl.zstd").write_bytes(b"non e' zstd")
        lette, non_leggibili = consumo.elenca_sessioni(base)
        check("un .zstd corrotto non fa cadere il comando ed e' contato", non_leggibili >= 1, str(non_leggibili))
        check("le sessioni sane si leggono lo stesso", any(s["id"] == "session-aaa" for s in lette))

        vuoto = base / "vuoto"
        os.environ["DSH_HOME"] = str(vuoto)
        codice, stdout, _ = esegui("totali")
        check(
            "cartella sessions assente: totali a zero ed exit 0",
            codice == 0 and "sessioni: 0" in stdout and "inputTokens: 0" in stdout,
            stdout,
        )

        codice, _, _ = esegui("sessioni", "--limite", "-1")
        check("--limite negativo -> exit 2", codice == 2, str(codice))

        codice, _, _ = esegui("boh")
        check("comando sconosciuto -> exit 2", codice == 2, str(codice))
    finally:
        if vecchio_home is None:
            os.environ.pop("DSH_HOME", None)
        else:
            os.environ["DSH_HOME"] = vecchio_home
        shutil.rmtree(base, ignore_errors=True)

    if FALLITI:
        print(f"\nFALLITO: {len(FALLITI)} controlli su {CONTROLLI} — {', '.join(FALLITI)}")
        return 1
    print(f"\nPASS: {CONTROLLI} controlli")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
