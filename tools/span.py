#!/usr/bin/env python3
"""Gli span di una sessione: per turno e passo, token, strumenti e durata.

    python3 tools/span.py [sessione] [--json]

Perche' esiste. `tools/consumo.py` dice quanto pesa una sessione intera; questo dice
dove: scorre il log DSH (l'ultima sessione, un id o un percorso) e per ogni coppia
(turn, step) mette in fila gli eventi che ci sono gia' — `step/start`, `step/end`,
`tool/call`, `assistant/message` con il blocco usage — e ne fa uno span: quando,
quanto e' durato, inputTokens, outputTokens, cacheReadTokens, quota di cache
(cacheReadTokens / (inputTokens + cacheReadTokens)) e i nomi degli strumenti chiamati.
I totali chiudono. Nessuna stima in euro: un listino non e' nel registro.

Lettura sola; i file `.zstd` passano da `consumo._righe`.

Uscita:
    0  fatto
    2  sessione inesistente o ambigua, argomenti sbagliati
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import consumo  # noqa: E402


class Problema(Exception):
    """Un errore controllato: si stampa ed esce 2."""


def _iso(ms: object) -> str:
    if isinstance(ms, bool) or not isinstance(ms, (int, float)):
        return ""
    try:
        return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (OverflowError, OSError, ValueError):
        return ""


def _trova(bersaglio: str, dsh_home: Path | None = None) -> Path:
    bersaglio = (bersaglio or "ultima").strip()
    if bersaglio == "ultima":
        file = consumo.trova_file(dsh_home)
        if not file:
            raise Problema("nessuna sessione trovata")
        return max(file, key=lambda p: p.stat().st_mtime)
    candidato = Path(bersaglio)
    if candidato.exists():
        if candidato.is_dir():
            dentro = [
                p
                for p in candidato.rglob("session*")
                if p.is_file() and p.name.endswith((".jsonl", ".jsonl.zstd"))
            ]
            if dentro:
                return sorted(dentro)[0]
            raise Problema(f"nella cartella {candidato} non c'e' un log di sessione")
        return candidato
    trovati = [
        p
        for p in consumo.trova_file(dsh_home)
        if bersaglio in p.parent.name or bersaglio in p.name
    ]
    if not trovati:
        raise Problema(f"nessuna sessione corrisponde a {bersaglio!r}")
    if len(trovati) > 1:
        esatti = [
            p
            for p in trovati
            if p.parent.name == bersaglio or p.parent.name.endswith(bersaglio)
        ]
        if len(esatti) == 1:
            return esatti[0]
        raise Problema(f"sessione ambigua: {len(trovati)} corrispondono a {bersaglio!r}")
    return trovati[0]


def span_sessione(percorso: Path) -> dict:
    """Gli span per (turn, step) letti dal log di una sessione."""
    identificatore = percorso.parent.name
    passi: dict[tuple[int, int], dict] = {}

    def passo(turno: int, step: int) -> dict:
        chiave = (turno, step)
        return passi.setdefault(
            chiave,
            {
                "turn": turno,
                "step": step,
                "inizio": None,
                "fine": None,
                "quando": None,
                "inputTokens": 0,
                "outputTokens": 0,
                "cacheReadTokens": 0,
                "strumenti": [],
            },
        )

    def chiave_di(dati: dict) -> tuple[int, int] | None:
        turno = dati.get("turn")
        step = dati.get("step")
        if isinstance(turno, bool) or isinstance(step, bool):
            return None
        if not isinstance(turno, (int, float)) or not isinstance(step, (int, float)):
            return None
        return int(turno), int(step)

    for riga in consumo._righe(percorso):
        riga = riga.strip()
        if not riga:
            continue
        try:
            record = json.loads(riga)
        except ValueError:
            continue
        if not isinstance(record, dict):
            continue
        tipo = record.get("type")
        if tipo == "session":
            if isinstance(record.get("id"), str) and record["id"]:
                identificatore = record["id"]
            continue
        dati = record.get("data")
        if not isinstance(dati, dict):
            continue
        tempo = record.get("time")
        if tipo not in ("step/start", "step/end", "assistant/message", "tool/call"):
            continue
        chiave = chiave_di(dati)
        if chiave is None:
            continue
        voce = passo(*chiave)
        if tipo == "step/start":
            voce["inizio"] = tempo
            if voce["quando"] is None:
                voce["quando"] = tempo
        elif tipo == "step/end":
            voce["fine"] = tempo
        elif tipo == "assistant/message":
            if voce["quando"] is None:
                voce["quando"] = tempo
            uso = dati.get("usage")
            if isinstance(uso, dict):
                for campo in ("inputTokens", "outputTokens", "cacheReadTokens"):
                    valore = uso.get(campo)
                    if isinstance(valore, bool) or not isinstance(valore, (int, float)):
                        continue
                    voce[campo] += int(valore)
        elif tipo == "tool/call":
            nome = dati.get("name")
            if isinstance(nome, str) and nome:
                voce["strumenti"].append(nome)

    span = []
    for chiave in sorted(passi):
        voce = passi[chiave]
        inizio = voce["inizio"]
        fine = voce["fine"]
        durata = (
            int(round(fine - inizio))
            if isinstance(inizio, (int, float))
            and not isinstance(inizio, bool)
            and isinstance(fine, (int, float))
            and not isinstance(fine, bool)
            and fine >= inizio
            else 0
        )
        input_totale = voce["inputTokens"] + voce["cacheReadTokens"]
        quota = (
            round(voce["cacheReadTokens"] / input_totale * 100, 1)
            if input_totale > 0
            else 0.0
        )
        span.append(
            {
                "turn": voce["turn"],
                "step": voce["step"],
                "quando": _iso(voce["quando"]),
                "durata_ms": durata,
                "inputTokens": voce["inputTokens"],
                "outputTokens": voce["outputTokens"],
                "cacheReadTokens": voce["cacheReadTokens"],
                "quota_cache_pct": quota,
                "strumenti": voce["strumenti"],
            }
        )

    totale_in = sum(s["inputTokens"] for s in span)
    totale_out = sum(s["outputTokens"] for s in span)
    totale_cache = sum(s["cacheReadTokens"] for s in span)
    input_complessivo = totale_in + totale_cache
    totale = {
        "span": len(span),
        "strumenti_chiamati": sum(len(s["strumenti"]) for s in span),
        "inputTokens": totale_in,
        "outputTokens": totale_out,
        "cacheReadTokens": totale_cache,
        "quota_cache_pct": (
            round(totale_cache / input_complessivo * 100, 1)
            if input_complessivo > 0
            else 0.0
        ),
        "durata_ms": sum(s["durata_ms"] for s in span),
    }
    return {
        "schema": 1,
        "sessione": identificatore,
        "file": str(percorso),
        "span": span,
        "totale": totale,
    }


def main(argv: list[str] | None = None) -> int:
    argomenti = argv if argv is not None else sys.argv[1:]
    parser = argparse.ArgumentParser(prog="span.py", description="Gli span di una sessione DSH")
    parser.add_argument("sessione", nargs="?", default="ultima", help="ultima | id | percorso")
    parser.add_argument("--json", action="store_true", help="uscita JSON")
    try:
        args = parser.parse_args(argomenti)
    except SystemExit as uscita:
        return int(uscita.code) if isinstance(uscita.code, int) else 2

    try:
        percorso = _trova(args.sessione)
        risultato = span_sessione(percorso)
    except (Problema, OSError) as errore:
        print(f"span: {errore}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(risultato, ensure_ascii=False, indent=2))
        return 0

    print(f"sessione: {risultato['sessione']}")
    for voce in risultato["span"]:
        strumenti = ", ".join(voce["strumenti"]) if voce["strumenti"] else "-"
        print(
            f"turn {voce['turn']} step {voce['step']}  {voce['quando'] or '-'}  "
            f"durata {voce['durata_ms']} ms  in={voce['inputTokens']}  "
            f"out={voce['outputTokens']}  cache={voce['cacheReadTokens']}  "
            f"({voce['quota_cache_pct']}%)  [{strumenti}]"
        )
    totale = risultato["totale"]
    print(
        f"totale: {totale['span']} span, {totale['strumenti_chiamati']} strumenti, "
        f"in={totale['inputTokens']} out={totale['outputTokens']} "
        f"cache={totale['cacheReadTokens']} ({totale['quota_cache_pct']}%), "
        f"{totale['durata_ms']} ms"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
