#!/usr/bin/env python3
"""Il linter delle skill deve vedere le violazioni vere e lasciar stare le skill sane (ENG-077)."""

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

import skill_lint  # noqa: E402

FALLITI: list[str] = []
CONTROLLI = 0

DESCRIZIONE = (
    "Questa e' una skill di prova con una descrizione abbastanza lunga da superare "
    "il minimo richiesto dal linter deterministico."
)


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
        codice = skill_lint.main(list(argomenti))
    return codice, stdout.getvalue(), stderr.getvalue()


def scrivi_skill(base: Path, nome: str, corpo: str = "## Come\n\nFare bene.\n", **campi: str) -> Path:
    cartella = base / nome
    cartella.mkdir(parents=True, exist_ok=True)
    righe = ["---", f"name: {campi.get('name', nome)}"]
    if "description" in campi:
        righe.append(f"description: {campi['description']}")
    elif "description_omessa" not in campi:
        righe.append(f"description: {DESCRIZIONE}")
    if "whenToUse" in campi:
        righe.append(f"whenToUse: {campi['whenToUse']}")
    righe.append("---")
    (cartella / "SKILL.md").write_text("\n".join(righe) + "\n" + corpo, encoding="utf-8")
    return cartella


def main() -> int:
    base = Path(tempfile.mkdtemp(prefix="skill-lint-test-"))
    try:
        sana = base / "sane"
        sana.mkdir()
        scrivi_skill(sana, "buona", whenToUse="quando serve")
        esito = skill_lint.controlla(sana)
        check(
            "una skill sana: VERDE, zero violazioni",
            esito["esito"] == "VERDE" and not esito["violazioni"],
            str(esito["violazioni"]),
        )

        senza_when = base / "senza-when"
        senza_when.mkdir()
        scrivi_skill(senza_when, "senza-when")
        esito = skill_lint.controlla(senza_when)
        check(
            "whenToUse mancante: solo avviso, resta VERDE",
            esito["esito"] == "VERDE"
            and any("whenToUse" in a for a in esito["avvisi"]),
            str(esito["avvisi"]),
        )

        casi = Path(tempfile.mkdtemp(dir=base, prefix="casi-"))
        (casi / "vuota").mkdir()
        scrivi_skill(casi, "senza-fm").joinpath("SKILL.md").write_text("## Solo testo\nciao\n", encoding="utf-8")
        scrivi_skill(casi, "nome-sbagliato", name="altro")
        scrivi_skill(casi, "descrizione-corta", description="troppo corta")
        scrivi_skill(casi, "descrizione-omessa", description_omessa="1")
        scrivi_skill(casi, "troppe-righe", corpo="## Titolo\n" + "\n".join(f"riga {i}" for i in range(501)) + "\n")
        scrivi_skill(casi, "troppi-byte", corpo="## Titolo\n" + "a" * 20004 + "\n")
        scrivi_skill(casi, "senza-intestazioni", corpo="solo testo, nessun titolo\n")
        scrivi_skill(casi, "uguale", name="stesso")
        scrivi_skill(casi, "diversa", name="stesso")

        esito = skill_lint.controlla(casi)
        testo = "\n".join(esito["violazioni"])
        check(
            "violazione attesa: troppe righe (>500)",
            "troppe-righe: " in testo and "righe (max 500)" in testo,
            testo,
        )
        for atteso, motivo in [
            ("vuota: manca SKILL.md", "vuota: manca SKILL.md"),
            ("senza-fm: frontmatter assente", "senza-fm: frontmatter assente"),
            ("nome-sbagliato: name 'altro' diverso dalla cartella", "nome sbagliato"),
            ("descrizione-corta: description lunga 12 caratteri", "descrizione corta"),
            ("descrizione-omessa: manca description", "descrizione omessa"),
            ("troppi-byte: ~", "troppi byte"),
            ("senza-intestazioni: nessuna intestazione ##", "senza intestazioni"),
            ("nome duplicato: stesso", "nome duplicato"),
        ]:
            check(f"violazione attesa: {motivo}", atteso in testo, testo)

        codice, _, _ = esegui("check", "--cartella", str(sana))
        check("CLI: cartella sana -> exit 0", codice == 0, str(codice))
        codice, stdout, _ = esegui("check", "--cartella", str(sana), "--json")
        try:
            dato = json.loads(stdout)
        except ValueError:
            dato = {}
        check(
            "CLI --json: schema 1, esito VERDE",
            codice == 0 and dato.get("schema") == 1 and dato.get("esito") == "VERDE",
            stdout,
        )
        codice, stdout, _ = esegui("check", "--cartella", str(casi))
        check(
            "CLI: cartella con violazioni -> exit 1 e le nomina",
            codice == 1 and "VIOLAZIONE" in stdout,
            stdout,
        )
        codice, _, _ = esegui("check", "--cartella", str(base / "inesistente"))
        check("CLI: cartella assente -> exit 1", codice == 1, str(codice))

        vere = skill_lint.controlla(RADICE / ".brain" / "skills")
        check(
            "le 10 skill vere del motore: zero violazioni",
            vere["esito"] == "VERDE" and not vere["violazioni"] and len(vere["skill"]) >= 10,
            str(vere["violazioni"]),
        )
        check(
            "tutte le skill vere stanno sotto i limiti",
            all(s["righe"] <= 500 and s["token_stimati"] <= 5000 for s in vere["skill"]),
            str([(s["cartella"], s["righe"], s["token_stimati"]) for s in vere["skill"]]),
        )
        codice, _, _ = esegui("check")
        check("CLI: default sulle skill vere -> exit 0", codice == 0, str(codice))
    finally:
        shutil.rmtree(base, ignore_errors=True)

    if FALLITI:
        print(f"\nFALLITO: {len(FALLITI)} controlli su {CONTROLLI} — {', '.join(FALLITI)}")
        return 1
    print(f"\nPASS: {CONTROLLI} controlli")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
