#!/usr/bin/env python3
"""La CI matrix deve dichiarare davvero i quattro sistemi e il profilo portabile (ENG-078)."""

from __future__ import annotations

import contextlib
import io
import sys
from pathlib import Path

import yaml

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE / "tools"))
sys.path.insert(0, str(RADICE / "tests"))

import ci as batteria  # noqa: E402

FALLITI: list[str] = []
CONTROLLI = 0

SISTEMI = ["ubuntu-latest", "windows-latest", "macos-latest", "macos-15-intel"]


def check(etichetta: str, condizione: bool, dettaglio: str = "") -> None:
    global CONTROLLI
    CONTROLLI += 1
    if condizione:
        print(f"  ok   {etichetta}")
    else:
        FALLITI.append(etichetta)
        print(f"  FAIL {etichetta}{': ' + dettaglio if dettaglio else ''}")


def main() -> int:
    workflow = RADICE / ".github" / "workflows" / "ci.yml"
    check("il workflow esiste", workflow.is_file(), str(workflow))
    if not workflow.is_file():
        print("\nFALLITO: il workflow non c'e'")
        return 1
    testo = workflow.read_text(encoding="utf-8")
    try:
        dato = yaml.safe_load(testo)
    except yaml.YAMLError as errore:
        dato = None
        check("il workflow e' YAML valido", False, str(errore))
    check(
        "il workflow ha dei jobs",
        isinstance(dato, dict) and isinstance(dato.get("jobs"), dict) and bool(dato["jobs"]),
    )
    jobs = dato.get("jobs", {}) if isinstance(dato, dict) else {}

    matrice = None
    for job in jobs.values():
        if not isinstance(job, dict):
            continue
        strategia = job.get("strategy")
        if isinstance(strategia, dict) and isinstance(strategia.get("matrix"), dict):
            if "os" in strategia["matrix"]:
                matrice = strategia["matrix"]
                break
    os_list = matrice.get("os", []) if isinstance(matrice, dict) else []
    for sistema in SISTEMI:
        check(f"sistema in matrice: {sistema}", sistema in os_list, str(os_list))
    python_list = [str(v) for v in matrice.get("python", [])] if isinstance(matrice, dict) else []
    check("Python 3.12 in matrice", "3.12" in python_list, str(python_list))

    comandi = []
    for job in jobs.values():
        if not isinstance(job, dict):
            continue
        for passo in job.get("steps", []) or []:
            if isinstance(passo, dict) and isinstance(passo.get("run"), str):
                comandi.append(passo["run"])
    uniti = "\n".join(comandi)
    check("installa PyYAML", "pip install" in uniti and "pyyaml" in uniti.lower(), uniti)
    check(
        "compila tutti i file Python (tools e tests)",
        "compileall" in uniti and "tools" in uniti and "tests" in uniti,
        uniti,
    )
    check(
        "esegue tests/ci.py --matrice",
        any("tests/ci.py --matrice" in comando for comando in comandi),
        uniti,
    )
    check(
        "usa actions/checkout e actions/setup-python",
        "actions/checkout" in testo and "actions/setup-python" in testo,
    )

    nomi_fast = [c.nome for c in batteria.controlli_fast()]
    for nome in sorted(batteria.CONTROLLI_MATRICE):
        check(f"{nome} e' un controllo veloce dichiarato", nome in nomi_fast, str(nomi_fast))

    scelti = [c.nome for c in batteria.controlli_del_profilo("matrice")]
    check(
        "il profilo matrice esegue esattamente CONTROLLI_MATRICE",
        sorted(scelti) == sorted(batteria.CONTROLLI_MATRICE),
        str(scelti),
    )
    pesanti = {"test-crawler", "test-sicurezza", "test-setup", "test-arti", "test-sandbox", "test-mcp"}
    check(
        "nessun controllo che usa la macchina o strumenti esterni nel profilo matrice",
        not (pesanti & set(scelti)),
        str(sorted(pesanti & set(scelti))),
    )
    check("fast resta intatto (contiene test-crawler e test-skill-lint)", "test-crawler" in nomi_fast and "test-skill-lint" in nomi_fast)
    check(
        "kit esclude i controlli ambiente",
        all(c.nome not in batteria.CONTROLLI_AMBIENTE for c in batteria.controlli_del_profilo("kit")),
    )
    check(
        "profilo sconosciuto -> fast",
        [c.nome for c in batteria.controlli_del_profilo("boh")] == nomi_fast,
    )

    with contextlib.redirect_stderr(io.StringIO()):
        try:
            codice = batteria.main(["--matrice", "--fast"])
        except SystemExit as uscita:
            codice = uscita.code if isinstance(uscita.code, int) else 2
    check("--matrice insieme a --fast -> exit 2", codice == 2, str(codice))

    if FALLITI:
        print(f"\nFALLITO: {len(FALLITI)} controlli su {CONTROLLI} — {', '.join(FALLITI)}")
        return 1
    print(f"\nPASS: {CONTROLLI} controlli")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
