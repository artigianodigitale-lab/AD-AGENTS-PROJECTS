#!/usr/bin/env python3
"""Le impronte devono essere stabili, cambiare con un byte, e verificare i manifest (ENG-079).

Include proprieta' generate da un seme fisso: stesso seme, stessi casi, stesso esito.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import random
import shutil
import sys
import tempfile
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE / "tools"))

import impronte  # noqa: E402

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
            codice = impronte.main(list(argomenti))
        except SystemExit as uscita:
            codice = uscita.code if isinstance(uscita.code, int) else 2
    return codice, stdout.getvalue(), stderr.getvalue()


def main() -> int:
    base = Path(tempfile.mkdtemp(prefix="impronte-test-"))
    fuori = Path(tempfile.mkdtemp(prefix="impronte-fuori-"))
    try:
        (base / "a.txt").write_text("ciao\n", encoding="utf-8")
        (base / "sub").mkdir()
        (base / "sub" / "b.bin").write_bytes(bytes(range(256)))

        primo = impronte.calcola([base], base=base)
        secondo = impronte.calcola([base], base=base)
        check("cartella: due file improntati", len(primo["impronte"]) == 2, str(primo["impronte"]))
        check(
            "ordine stabile per percorso",
            [v["percorso"] for v in primo["impronte"]] == ["a.txt", "sub/b.bin"],
            str([v["percorso"] for v in primo["impronte"]]),
        )
        check("idempotente: due giri, stesso risultato", primo == secondo)
        check("radice esadecimale da 64", len(primo["radice"]) == 64, primo["radice"])
        check(
            "le impronte sono SHA-256 veri",
            primo["impronte"][0]["sha256"] == hashlib.sha256(b"ciao\n").hexdigest(),
        )
        check("i byte sono contati", primo["impronte"][0]["byte"] == 5)

        manifest = base / "manifest.json"
        manifest.write_text(json.dumps(primo, ensure_ascii=False, indent=2), encoding="utf-8")
        codice, stdout, _ = esegui("verifica", str(manifest), "--json")
        try:
            dato = json.loads(stdout)
        except ValueError:
            dato = {}
        check(
            "verifica manifest intatto: VERDE, exit 0",
            codice == 0 and dato.get("esito") == "VERDE" and dato.get("diversi") == 0,
            stdout,
        )

        (base / "sub" / "b.bin").write_bytes(bytes([255]) + bytes(range(1, 256)))
        codice, stdout, _ = esegui("verifica", str(manifest), "--json")
        try:
            dato = json.loads(stdout)
        except ValueError:
            dato = {}
        esiti = {v["percorso"]: v["esito"] for v in dato.get("voci", [])}
        check(
            "un byte cambiato -> DIVERSO, exit 1",
            codice == 1 and esiti.get("sub/b.bin") == "DIVERSO",
            str(dato.get("voci", [])),
        )

        (base / "a.txt").unlink()
        codice, stdout, _ = esegui("verifica", str(manifest))
        check(
            "un file tolto -> MANCANTE, exit 1",
            codice == 1 and "MANCANTE" in stdout and "a.txt" in stdout,
            stdout,
        )

        codice, _, _ = esegui("verifica", str(base / "non-esiste.json"))
        check("manifest inesistente -> exit 2", codice == 2, str(codice))
        codice, _, _ = esegui("verifica", "--base", str(base))
        check("argomenti sbagliati -> exit 2", codice == 2, str(codice))

        (fuori / "segreta.txt").write_text("fuori", encoding="utf-8")
        codice, _, stderr = esegui("calcola", str(fuori / "segreta.txt"), "--base", str(base))
        check("file fuori dalla base -> exit 2", codice == 2, stderr)

        # Proprieta' con seme fisso: per ogni caso l'impronta e' quella di hashlib, e
        # cambiare un byte cambia l'impronta.
        generatore = random.Random(20261230)
        lavoro = base / "proprieta"
        lavoro.mkdir()
        proprie_ok = True
        for indice in range(25):
            dati = generatore.randbytes(generatore.randint(0, 80))
            file = lavoro / f"caso-{indice:02d}.bin"
            file.write_bytes(dati)
            calcolo = impronte.calcola([file], base=lavoro)
            atteso = hashlib.sha256(dati).hexdigest()
            if calcolo["impronte"][0]["sha256"] != atteso:
                proprie_ok = False
                break
            if dati:
                punto = generatore.randrange(len(dati))
                mutato = bytearray(dati)
                mutato[punto] ^= 0xFF
                file.write_bytes(bytes(mutato))
                dopo = impronte.calcola([file], base=lavoro)
                if dopo["impronte"][0]["sha256"] == atteso:
                    proprie_ok = False
                    break
        check("proprieta' seeded: 25 casi coerenti con hashlib e sensibili a un byte", proprie_ok)

        codice, stdout, _ = esegui("calcola", str(lavoro), "--base", str(lavoro))
        check(
            "CLI calcola: stampa righe sha256sum e la radice",
            codice == 0 and "radice:" in stdout and len(stdout.splitlines()) >= 26,
            stdout[:200],
        )
    finally:
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(fuori, ignore_errors=True)

    if FALLITI:
        print(f"\nFALLITO: {len(FALLITI)} controlli su {CONTROLLI} — {', '.join(FALLITI)}")
        return 1
    print(f"\nPASS: {CONTROLLI} controlli")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
