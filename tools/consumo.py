#!/usr/bin/env python3
"""Il consumo dei token: cosa i log delle sessioni dicono davvero.

    python3 tools/consumo.py sessioni [--limite N] [--json]
    python3 tools/consumo.py totali [--json]

Perche' esiste. Ogni sessione DSH registra, dentro i messaggi dell'assistente, il
consumo dichiarato dal provider: `inputTokens`, `outputTokens`, `cacheReadTokens`.
Sommati dicono due cose che a occhio non si vedono: quanto pesa una sessione e quanta
parte dell'input viene davvero letta dalla cache. Misurato sui log veri il 2026-12-30:
`cacheReadTokens` puo' superare `inputTokens` (es. 556.288 contro 93.705), quindi
`inputTokens` e' il nuovo input e la quota giusta e'
`cacheReadTokens / (inputTokens + cacheReadTokens)`. Il prefisso stabile lo protegge gia'
`tools/prefisso.py`, in batteria; qui si misura l'esito, senza stimare: i numeri li
scrive il provider.

I log stanno in `$DSH_HOME/sessions/**/session*.jsonl(.zstd)`, di default `~/.dsh`.
I file `.zstd` si leggono con `zstdcat` (o col modulo `zstandard`); se mancano finiscono
in `non_leggibili` e il comando lo dichiara, senza cadere. Sola lettura: non scrive
niente nelle sessioni.

Uscita:
    0  fatto (anche se qualche file non si legge: il numero e' dichiarato)
    2  argomento sbagliato
"""

from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

#: I campi che il provider scrive nel blocco usage. Gli altri numeri, se ci sono,
#: si conservano a parte in `altri_usi`.
CAMPI_USO = ("inputTokens", "outputTokens", "cacheReadTokens")


def _dsh_home() -> Path:
    valore = os.environ.get("DSH_HOME")
    return Path(valore) if valore else Path.home() / ".dsh"


def _sessions_dir(dsh_home: Path | None = None) -> Path:
    return (dsh_home or _dsh_home()) / "sessions"


#: Un frame zstd comincia con questi quattro byte (magic 0xFD2FB528, little endian).
MAGIC_ZSTD = b"\x28\xb5\x2f\xfd"


def _zstd_valido(percorso: Path) -> bool:
    """Controlla la testa del file: zstdcat su un file qualunque esce 0 e lo copia."""
    try:
        with percorso.open("rb") as file:
            testa = file.read(4)
    except OSError:
        return False
    if len(testa) < 4:
        return False
    if testa == MAGIC_ZSTD:
        return True
    # Frame «skippable»: 0x184D2A50..0x184D2A5F in little endian.
    return 0x50 <= testa[0] <= 0x5F and testa[1:] == b"\x2a\x4d\x18"


def _righe(percorso: Path):
    """Le righe del file, sciolte anche se e' compresso. Solleva OSError se non si apre."""
    if percorso.name.endswith(".zstd"):
        if not _zstd_valido(percorso):
            raise OSError(f"{percorso.name} non e' un file zstd valido")
        eseguibile = shutil.which("zstdcat")
        if eseguibile:
            processo = subprocess.Popen(
                [eseguibile, str(percorso)],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            try:
                assert processo.stdout is not None
                for riga in processo.stdout:
                    yield riga.decode("utf-8", errors="replace")
            finally:
                if processo.stdout is not None:
                    processo.stdout.close()
                codice = processo.wait()
            if codice != 0:
                raise OSError(f"zstdcat e' uscito con codice {codice}")
            return
        try:
            import zstandard  # type: ignore
        except ImportError as errore:
            raise OSError("serve zstdcat o il modulo zstandard per i file .zstd") from errore
        with percorso.open("rb") as file:
            lettore = zstandard.ZstdDecompressor().stream_reader(file)
            try:
                testo = io.TextIOWrapper(lettore, encoding="utf-8", errors="replace")
                for riga in testo:
                    yield riga
            finally:
                lettore.close()
        return
    with percorso.open(encoding="utf-8", errors="replace") as file:
        for riga in file:
            yield riga


def riassunto_sessione(percorso: Path) -> dict:
    """Il consumo di una sessione: id, data, messaggi, i tre totali e la quota cache."""
    identificatore = percorso.parent.name
    quando = ""
    messaggi = 0
    uso = {campo: 0 for campo in CAMPI_USO}
    extra: dict[str, int] = {}
    righe_non_valide = 0

    for riga in _righe(percorso):
        riga = riga.strip()
        if not riga:
            continue
        try:
            record = json.loads(riga)
        except ValueError:
            righe_non_valide += 1
            continue
        if not isinstance(record, dict):
            continue
        if record.get("type") == "session":
            if isinstance(record.get("id"), str) and record["id"]:
                identificatore = record["id"]
            creato = record.get("createdAt")
            if isinstance(creato, (int, float)) and not isinstance(creato, bool):
                try:
                    quando = datetime.fromtimestamp(
                        creato / 1000, timezone.utc
                    ).strftime("%Y-%m-%dT%H:%M:%SZ")
                except (OverflowError, OSError, ValueError):
                    quando = ""
        if record.get("type") == "assistant/message":
            messaggi += 1
        dati = record.get("data")
        if isinstance(dati, dict) and isinstance(dati.get("usage"), dict):
            for chiave, valore in dati["usage"].items():
                if isinstance(valore, bool) or not isinstance(valore, (int, float)):
                    continue
                numero = int(valore)
                if chiave in uso:
                    uso[chiave] += numero
                else:
                    extra[chiave] = extra.get(chiave, 0) + numero

    input_totale = uso["inputTokens"] + uso["cacheReadTokens"]
    quota = round(uso["cacheReadTokens"] / input_totale * 100, 1) if input_totale > 0 else 0.0
    sessione = {
        "id": identificatore,
        "data": quando,
        "messaggi": messaggi,
        **uso,
        "quota_cache_pct": quota,
        "righe_non_valide": righe_non_valide,
    }
    if extra:
        sessione["altri_usi"] = extra
    return sessione


def trova_file(dsh_home: Path | None = None) -> list[Path]:
    base = _sessions_dir(dsh_home)
    if not base.is_dir():
        return []
    trovati: list[Path] = []
    for percorso in base.rglob("session*"):
        if percorso.is_file() and percorso.name.endswith((".jsonl", ".jsonl.zstd")):
            trovati.append(percorso)
    return trovati


def elenca_sessioni(dsh_home: Path | None = None) -> tuple[list[dict], int]:
    """Le sessioni lette (dalla piu' recente) e il numero di file illeggibili."""
    sessioni: list[dict] = []
    non_leggibili = 0
    for percorso in sorted(trova_file(dsh_home)):
        try:
            sessioni.append(riassunto_sessione(percorso))
        except OSError:
            non_leggibili += 1
    sessioni.sort(key=lambda s: (s.get("data") or "", s.get("id") or ""), reverse=True)
    return sessioni, non_leggibili


def totali(sessioni: list[dict]) -> dict:
    somma = {campo: 0 for campo in CAMPI_USO}
    messaggi = 0
    for sessione in sessioni:
        for campo in CAMPI_USO:
            somma[campo] += int(sessione.get(campo, 0))
        messaggi += int(sessione.get("messaggi", 0))
    input_totale = somma["inputTokens"] + somma["cacheReadTokens"]
    quota = round(somma["cacheReadTokens"] / input_totale * 100, 1) if input_totale > 0 else 0.0
    return {
        "sessioni": len(sessioni),
        "messaggi": messaggi,
        **somma,
        "quota_cache_pct": quota,
    }


def main(argv: list[str] | None = None) -> int:
    argomenti = argv if argv is not None else sys.argv[1:]
    parser = argparse.ArgumentParser(prog="consumo.py", description="Il consumo dei token dalle sessioni")
    sotto = parser.add_subparsers(dest="comando", required=True)

    sessioni_cmd = sotto.add_parser("sessioni", help="elenca le sessioni")
    sessioni_cmd.add_argument("--limite", type=int, default=20, help="quante sessioni (0 = tutte)")
    sessioni_cmd.add_argument("--json", action="store_true", help="uscita JSON")

    totali_cmd = sotto.add_parser("totali", help="somma tutte le sessioni")
    totali_cmd.add_argument("--json", action="store_true", help="uscita JSON")

    try:
        args = parser.parse_args(argomenti)
    except SystemExit as uscita:
        return int(uscita.code) if isinstance(uscita.code, int) else 2

    if args.comando == "sessioni":
        if args.limite < 0:
            print("consumo: --limite non puo' essere negativo", file=sys.stderr)
            return 2
        sessioni, non_leggibili = elenca_sessioni()
        if args.limite:
            sessioni = sessioni[: args.limite]
        if args.json:
            print(
                json.dumps(
                    {"schema": 1, "sessioni": sessioni, "non_leggibili": non_leggibili},
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0
        if not sessioni:
            print("nessuna sessione")
        for sessione in sessioni:
            print(
                f"{sessione['id']}  {sessione.get('data') or '-'}  {sessione['messaggi']} msg  "
                f"in={sessione['inputTokens']}  out={sessione['outputTokens']}  "
                f"cache={sessione['cacheReadTokens']}  ({sessione['quota_cache_pct']}%)"
            )
        if non_leggibili:
            print(f"non leggibili: {non_leggibili}", file=sys.stderr)
        return 0

    if args.comando == "totali":
        sessioni, non_leggibili = elenca_sessioni()
        sommario = totali(sessioni)
        if args.json:
            print(
                json.dumps(
                    {"schema": 1, "totale": sommario, "non_leggibili": non_leggibili},
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0
        print(f"sessioni: {sommario['sessioni']}")
        print(f"messaggi: {sommario['messaggi']}")
        print(f"inputTokens: {sommario['inputTokens']}")
        print(f"outputTokens: {sommario['outputTokens']}")
        print(f"cacheReadTokens: {sommario['cacheReadTokens']}")
        print(f"quota cache: {sommario['quota_cache_pct']}%")
        print(f"non leggibili: {non_leggibili}")
        return 0

    print(f"consumo: comando sconosciuto: {args.comando}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
