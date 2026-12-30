#!/usr/bin/env python3
"""Gli span di sessione devono leggere gli eventi veri (ENG-080)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE / "tools"))

import span  # noqa: E402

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
            codice = span.main(list(argomenti))
        except SystemExit as uscita:
            codice = uscita.code if isinstance(uscita.code, int) else 2
    return codice, stdout.getvalue(), stderr.getvalue()


def evento(tipo: str, tempo: int, dati: dict | None = None) -> str:
    return json.dumps({"type": tipo, "seq": 0, "time": tempo, "data": dati or {}})


def sessione(sid: str, base_tempo: int) -> str:
    righe = [
        json.dumps({"type": "session", "version": 4, "id": sid, "createdAt": base_tempo, "cwd": "/x"}),
        evento("step/start", base_tempo + 1000, {"turn": 1, "step": 1}),
        evento(
            "assistant/message",
            base_tempo + 1100,
            {"turn": 1, "step": 1, "usage": {"inputTokens": 100, "outputTokens": 10, "cacheReadTokens": 300}},
        ),
        evento("tool/call", base_tempo + 1200, {"turn": 1, "step": 1, "name": "bash", "arguments": "{}"}),
        evento("tool/call", base_tempo + 1300, {"turn": 1, "step": 1, "name": "read", "arguments": "{}"}),
        evento("step/end", base_tempo + 2000, {"turn": 1, "step": 1}),
        evento("step/start", base_tempo + 3000, {"turn": 1, "step": 2}),
        evento(
            "assistant/message",
            base_tempo + 3100,
            {"turn": 1, "step": 2, "usage": {"inputTokens": 50, "outputTokens": 5, "cacheReadTokens": 0}},
        ),
        evento("step/end", base_tempo + 3500, {"turn": 1, "step": 2}),
        "riga non json",
    ]
    return "\n".join(righe) + "\n"


def main() -> int:
    base = Path(tempfile.mkdtemp(prefix="span-test-"))
    vecchio_home = os.environ.get("DSH_HOME")
    try:
        sessioni = base / "sessions" / "progetto"
        prima = sessioni / "session-span-1"
        prima.mkdir(parents=True)
        file = prima / "session.v4.jsonl"
        file.write_text(sessione("session-span-1", 1798122960000), encoding="utf-8")

        dato = span.span_sessione(file)
        check("due span per due passi", len(dato["span"]) == 2, str(len(dato["span"])))
        uno = dato["span"][0]
        check(
            "primo span: turn 1 step 1, 1000 ms, 100/10/300, quota 75.0%",
            uno["turn"] == 1
            and uno["step"] == 1
            and uno["durata_ms"] == 1000
            and uno["inputTokens"] == 100
            and uno["outputTokens"] == 10
            and uno["cacheReadTokens"] == 300
            and uno["quota_cache_pct"] == 75.0,
            str(uno),
        )
        check("primo span: strumenti bash e read in ordine", uno["strumenti"] == ["bash", "read"], str(uno["strumenti"]))
        check("primo span: data ISO UTC", uno["quando"].endswith("Z") and len(uno["quando"]) == 20, uno["quando"])
        due = dato["span"][1]
        check(
            "secondo span: 500 ms, 50/5/0, quota 0.0%, nessuno strumento",
            due["durata_ms"] == 500
            and due["inputTokens"] == 50
            and due["cacheReadTokens"] == 0
            and due["quota_cache_pct"] == 0.0
            and due["strumenti"] == [],
            str(due),
        )
        tot = dato["totale"]
        check(
            "totali: 2 span, 2 strumenti, 150/15/300, quota 66.7%, 1500 ms",
            tot["span"] == 2
            and tot["strumenti_chiamati"] == 2
            and tot["inputTokens"] == 150
            and tot["outputTokens"] == 15
            and tot["cacheReadTokens"] == 300
            and tot["quota_cache_pct"] == 66.7
            and tot["durata_ms"] == 1500,
            str(tot),
        )

        os.environ["DSH_HOME"] = str(base)
        codice, stdout, _ = esegui("session-span-1", "--json")
        try:
            dato_cli = json.loads(stdout)
        except ValueError:
            dato_cli = {}
        check(
            "CLI per id con --json: schema 1 e totali giusti",
            codice == 0 and dato_cli.get("schema") == 1 and dato_cli.get("totale") == tot,
            stdout[:300],
        )
        codice, stdout, _ = esegui()
        check("CLI senza argomenti: prende l'ultima sessione", codice == 0 and "session-span-1" in stdout, stdout[:200])
        codice, stdout, _ = esegui("session-span-1")
        check(
            "CLI testo: mostra turn, step e strumenti",
            codice == 0 and "turn 1 step 1" in stdout and "bash, read" in stdout and "totale:" in stdout,
            stdout[:300],
        )
        codice, stdout, _ = esegui(str(file), "--json")
        check("CLI con percorso file: funziona", codice == 0 and "session-span-1" in stdout, stdout[:200])

        seconda = sessioni / "session-altra"
        seconda.mkdir()
        file2 = seconda / "session.v4.jsonl"
        file2.write_text(sessione("session-altra", 1798122970000), encoding="utf-8")
        adesso = 2_000_000_000
        os.utime(file, (adesso, adesso))
        os.utime(file2, (adesso + 100, adesso + 100))
        codice, stdout, _ = esegui("--json")
        try:
            ultima = json.loads(stdout).get("sessione")
        except ValueError:
            ultima = ""
        check("CLI senza argomenti: sceglie la sessione piu' recente", codice == 0 and ultima == "session-altra", str(ultima))

        ambigua_a = sessioni / "session-dup-a"
        ambigua_b = sessioni / "session-dup-b"
        ambigua_a.mkdir()
        ambigua_b.mkdir()
        (ambigua_a / "session.v4.jsonl").write_text(sessione("dup-a", 1798122980000), encoding="utf-8")
        (ambigua_b / "session.v4.jsonl").write_text(sessione("dup-b", 1798122980000), encoding="utf-8")
        codice, _, stderr = esegui("dup", "--json")
        check("id ambiguo -> exit 2", codice == 2 and "ambigua" in stderr, stderr)
        codice, _, stderr = esegui("inesistente-xyz")
        check("id inesistente -> exit 2", codice == 2, stderr)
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
