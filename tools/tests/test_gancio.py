#!/usr/bin/env python3
"""Gli hook per Claude Code e Codex devono negare davvero fuori contract (ENG-081)."""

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

import gancio  # noqa: E402
import setup as installatore  # noqa: E402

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


def prepara_motore(base: Path) -> Path:
    """Un motore finto: tools copiati, sede.yaml e una cartella progetto protetta."""
    motore = base / "motore"
    (motore / "tools").mkdir(parents=True)
    for file in (RADICE / "tools").glob("*.py"):
        shutil.copy2(file, motore / "tools" / file.name)
    (motore / "contratti" / "societa").mkdir(parents=True)
    (motore / "sede.yaml").write_text(
        'ceo:\n  nome: "Prova"\nmacchina:\n  nome: "Motore Di Prova"\n  progetti: ""\n',
        encoding="utf-8",
    )
    (motore / "1. Progetto Di Prova").mkdir()
    return motore


def chiama(motore: Path, evento: dict | str) -> tuple[int, dict, str, str]:
    ingresso = evento if isinstance(evento, str) else json.dumps(evento)
    esito = subprocess.run(
        [sys.executable, str(RADICE / "tools" / "gancio.py"), "--radice", str(motore)],
        input=ingresso,
        capture_output=True,
        text=True,
        timeout=60,
    )
    testo = esito.stdout.strip()
    try:
        dato = json.loads(testo) if testo else {}
    except ValueError:
        dato = {"_non_json": testo}
    return esito.returncode, dato, esito.stdout, esito.stderr


def nega(dato: dict) -> bool:
    return (
        isinstance(dato, dict)
        and dato.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"
    )


def main() -> int:
    base = Path(tempfile.mkdtemp(prefix="gancio-test-"))
    casa = base / "casa"
    casa.mkdir()
    vecchio_home = {k: os.environ.get(k) for k in ("HOME", "USERPROFILE", "CODEX_HOME")}
    try:
        motore = prepara_motore(base)
        protetto = motore / "1. Progetto Di Prova" / "x.txt"

        codice, dato, stdout, stderr = chiama(
            motore,
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "Write",
                "tool_input": {"file_path": str(protetto)},
                "cwd": str(motore),
            },
        )
        check(
            "Write in cartella protetta -> deny, exit 0, motivo presente",
            codice == 0
            and nega(dato)
            and bool(dato["hookSpecificOutput"].get("permissionDecisionReason")),
            f"{codice} {stdout} {stderr}",
        )

        codice, dato, stdout, _ = chiama(
            motore,
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "Write",
                "tool_input": {"file_path": str(motore / "libero.txt")},
                "cwd": str(motore),
            },
        )
        check("Write fuori dalle cartelle protette -> nessuna risposta", codice == 0 and stdout == "", stdout)

        codice, dato, stdout, _ = chiama(
            motore,
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "Edit",
                "tool_input": {"file_path": "1. Progetto Di Prova/x.txt"},
                "cwd": str(motore),
            },
        )
        check("Edit con percorso relativo alla cwd protetta -> deny", codice == 0 and nega(dato), stdout)

        codice, dato, stdout, _ = chiama(
            motore,
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "NotebookEdit",
                "tool_input": {"notebook_path": str(protetto)},
                "cwd": str(motore),
            },
        )
        check("NotebookEdit in cartella protetta -> deny", codice == 0 and nega(dato), stdout)

        codice, dato, stdout, _ = chiama(
            motore,
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "Bash",
                "tool_input": {"command": 'echo x > "1. Progetto Di Prova/x.txt"'},
                "cwd": str(motore),
            },
        )
        check("Bash che scrive in cartella protetta -> deny", codice == 0 and nega(dato), stdout)

        codice, dato, stdout, _ = chiama(
            motore,
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "Bash",
                "tool_input": {"command": "ls -la"},
                "cwd": str(motore),
            },
        )
        check("Bash di sola lettura -> nessuna risposta", codice == 0 and stdout == "", stdout)

        patch_protetto = (
            "*** Begin Patch\n"
            "*** Add File: 1. Progetto Di Prova/nuovo.py\n"
            "+x = 1\n"
            "*** End Patch\n"
        )
        codice, dato, stdout, _ = chiama(
            motore,
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "apply_patch",
                "tool_input": {"command": patch_protetto},
                "cwd": str(motore),
            },
        )
        check("apply_patch che tocca una cartella protetta -> deny", codice == 0 and nega(dato), stdout)

        patch_libero = "*** Begin Patch\n*** Update File: libero.txt\n@@\n+x\n*** End Patch\n"
        codice, dato, stdout, _ = chiama(
            motore,
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "apply_patch",
                "tool_input": {"command": patch_libero},
                "cwd": str(motore),
            },
        )
        check("apply_patch fuori dalle cartelle protette -> nessuna risposta", codice == 0 and stdout == "", stdout)

        codice, dato, stdout, _ = chiama(
            motore,
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "apply_patch",
                "tool_input": {"command": "*** Begin Patch\nsenza intestazioni\n*** End Patch\n"},
                "cwd": str(motore),
            },
        )
        check("apply_patch senza percorsi -> deny (fail-closed)", codice == 0 and nega(dato), stdout)

        codice, dato, stdout, _ = chiama(
            motore,
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "Read",
                "tool_input": {"file_path": str(protetto)},
                "cwd": str(motore),
            },
        )
        check("strumento di sola lettura -> nessuna risposta", codice == 0 and stdout == "", stdout)

        codice, dato, stdout, _ = chiama(motore, "non e' json")
        check("stdin non JSON -> deny (fail-closed)", codice == 0 and nega(dato), stdout)

        rotto = base / "senza-verificatore"
        rotto.mkdir()
        codice, dato, stdout, _ = chiama(
            rotto,
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "Write",
                "tool_input": {"file_path": str(rotto / "x.txt")},
                "cwd": str(rotto),
            },
        )
        check("verificatore assente -> deny (fail-closed)", codice == 0 and nega(dato), stdout)

        # --- installa / disinstalla -------------------------------------------------
        settings = casa / ".claude" / "settings.json"
        settings.parent.mkdir(parents=True)
        settings.write_text(
            json.dumps(
                {
                    "theme": "scuro",
                    "hooks": {
                        "PreToolUse": [
                            {
                                "matcher": "Bash",
                                "hooks": [{"type": "command", "command": "altro-gancio"}],
                            }
                        ]
                    },
                }
            ),
            encoding="utf-8",
        )
        uscita = io.StringIO()
        with contextlib.redirect_stdout(uscita):
            codice = gancio.main(
                ["installa", "--ambiente", "claude-code", "--home", str(casa), "--radice", str(motore)]
            )
        dati = json.loads(settings.read_text(encoding="utf-8"))
        gruppi = dati["hooks"]["PreToolUse"]
        nostri = [
            g
            for g in gruppi
            if any("gancio.py" in h.get("command", "") for h in g.get("hooks", []))
        ]
        check(
            "installa claude-code: montato, preserva tema e altro gancio",
            codice == 0
            and dati.get("theme") == "scuro"
            and len(gruppi) == 2
            and len(nostri) == 1
            and str(motore) in nostri[0]["hooks"][0]["command"],
            f"{uscita.getvalue()} {dati}",
        )
        utente = json.dumps(dati, sort_keys=True)
        with contextlib.redirect_stdout(uscita):
            codice = gancio.main(
                ["installa", "--ambiente", "claude-code", "--home", str(casa), "--radice", str(motore)]
            )
        check(
            "installa claude-code e' idempotente",
            codice == 0
            and "gia' a posto" in uscita.getvalue()
            and json.dumps(json.loads(settings.read_text(encoding="utf-8")), sort_keys=True) == utente,
            uscita.getvalue(),
        )

        uscita = io.StringIO()
        with contextlib.redirect_stdout(uscita):
            gancio.main(
                ["installa", "--ambiente", "codex", "--home", str(casa), "--radice", str(motore)]
            )
        codex_cfg = json.loads((casa / ".codex" / "hooks.json").read_text(encoding="utf-8"))
        gruppo_codex = codex_cfg["hooks"]["PreToolUse"][0]
        check(
            "installa codex: hooks.json con matcher e timeout",
            gruppo_codex["matcher"] == "Bash|apply_patch"
            and gruppo_codex["hooks"][0].get("timeout") == 30
            and "gancio.py" in gruppo_codex["hooks"][0]["command"],
            str(codex_cfg),
        )

        altra = base / "altra-sede"
        altra.mkdir()
        uscita = io.StringIO()
        with contextlib.redirect_stdout(uscita):
            gancio.main(
                ["installa", "--ambiente", "claude-code", "--home", str(casa), "--radice", str(altra)]
            )
        dati = json.loads(settings.read_text(encoding="utf-8"))
        nostri_dopo = [
            h
            for g in dati["hooks"]["PreToolUse"]
            for h in g.get("hooks", [])
            if "gancio.py" in h.get("command", "")
        ]
        check(
            "motore spostato: il percorso del gancio si aggiorna",
            "aggiornato" in uscita.getvalue()
            and len(nostri_dopo) == 1
            and str(altra) in nostri_dopo[0]["command"],
            uscita.getvalue(),
        )

        with contextlib.redirect_stdout(uscita):
            gancio.main(["disinstalla", "--ambiente", "claude-code", "--home", str(casa)])
        dati = json.loads(settings.read_text(encoding="utf-8"))
        rimasti = dati["hooks"]["PreToolUse"]
        check(
            "disinstalla claude-code: toglie solo la nostra voce",
            len(rimasti) == 1 and rimasti[0]["hooks"][0]["command"] == "altro-gancio" and dati.get("theme") == "scuro",
            str(dati),
        )
        with contextlib.redirect_stdout(uscita):
            codice = gancio.main(["disinstalla", "--ambiente", "claude-code", "--home", str(casa)])
        check("disinstalla due volte: non c'era", codice == 0 and "non c'era" in uscita.getvalue(), uscita.getvalue())

        con_pochissimo = base / "fresca"
        con_pochissimo.mkdir()
        uscita = io.StringIO()
        with contextlib.redirect_stdout(uscita):
            gancio.main(
                ["installa", "--ambiente", "claude-code", "--home", str(con_pochissimo), "--radice", str(motore), "--check"]
            )
        check(
            "--check non scrive e dice da aggiungere",
            "da aggiungere" in uscita.getvalue()
            and not (con_pochissimo / ".claude" / "settings.json").exists(),
            uscita.getvalue(),
        )

        rotta = base / "json-rotto"
        (rotta / ".claude").mkdir(parents=True)
        (rotta / ".claude" / "settings.json").write_text("non e' json", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            codice = gancio.main(
                ["installa", "--ambiente", "claude-code", "--home", str(rotta), "--radice", str(motore)]
            )
        check(
            "configurazione non JSON: non tocca e esce 2",
            codice == 2 and (rotta / ".claude" / "settings.json").read_text(encoding="utf-8") == "non e' json",
            str(codice),
        )

        # --- setup.py ---------------------------------------------------------------
        os.environ["HOME"] = str(casa)
        os.environ["USERPROFILE"] = str(casa)
        os.environ.pop("CODEX_HOME", None)
        esito_installa = installatore.installa_gancio("claude-code")
        check(
            "setup.installa_gancio: monta il gancio",
            "montato" in esito_installa or "gia' a posto" in esito_installa,
            esito_installa,
        )
        esiti = installatore.prova("claude-code")
        tutti_ok = all(ok for ok, _ in esiti)
        check(
            "setup.prova('claude-code'): il cancello e l'hook rifiutano, la scrittura libera passa, la configurazione dichiara il gancio",
            tutti_ok and len(esiti) >= 5,
            str(esiti),
        )
        esiti = installatore.prova("codex")
        check(
            "setup.prova('codex'): l'hook rifiuta e ammette",
            all(ok for ok, _ in esiti),
            str(esiti),
        )
        da_togliere = installatore.disinstalla_gancio("claude-code")
        check("setup.disinstalla_gancio: rimosso", da_togliere == "rimosso", da_togliere)
    finally:
        for chiave, valore in vecchio_home.items():
            if valore is None:
                os.environ.pop(chiave, None)
            else:
                os.environ[chiave] = valore
        shutil.rmtree(base, ignore_errors=True)

    if FALLITI:
        print(f"\nFALLITO: {len(FALLITI)} controlli su {CONTROLLI} — {', '.join(FALLITI)}")
        return 1
    print(f"\nPASS: {CONTROLLI} controlli")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
