#!/usr/bin/env python3
"""Il gancio del cancello per Claude Code e Codex.

    python3 tools/gancio.py                          # modalita' hook: evento JSON su stdin
    python3 tools/gancio.py installa --ambiente claude-code|codex [--home DIR] [--radice DIR] [--check]
    python3 tools/gancio.py disinstalla --ambiente claude-code|codex [--home DIR]

Perche' esiste. Il cancello dei contract (`tools/contract_scope.py`) e' l'autorita'; il
plugin DSH lo interroga dentro DSH. Claude Code e Codex espongono lo stesso gancio
`PreToolUse`: un comando che riceve l'evento in JSON su stdin e puo' rispondere
`permissionDecision: deny` su stdout. Uno script solo serve tutti e due, perche' il
protocollo e' lo stesso.

Cosa controlla:
  - scritture di file (`Write`, `Edit`, `MultiEdit`, `NotebookEdit` di Claude Code):
    `contract_scope.py check <percorso>`;
  - `apply_patch` (Codex): i percorsi del patch (Add/Update/Delete/Move), uno per uno;
  - `Bash`: `contract_scope.py check-command <comando> --cwd <cwd>`.
Se il verificatore manca, e' lento o risponde male, il diniego e' la risposta
(fail-closed): il silenzio non e' un permesso.

Cosa NON copre (dichiarato): gli strumenti sconosciuti o di sola lettura passano; le
chiamate MCP non vengono ispezionate. L'accensione obbligatoria (`ENG-074`) resta
l'interruttore del plugin DSH e non e' replicata qui.

Configurazione:
  - Claude Code: `~/.claude/settings.json` (chiave `hooks.PreToolUse`)
  - Codex: `$CODEX_HOME/hooks.json` o `~/.codex/hooks.json`
Si aggiunge/toglie solo la nostra voce, preservando il resto. Codex chiede di fidarsi
dei ganci con `/hooks` prima che partano: e' scritto nel messaggio di installazione.

Uscita: la modalita' hook esce sempre 0 (il diniego e' nel JSON); installa/disinstalla
escono 0 se fatto, 2 su errore.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parents[1]
EVENTO = "PreToolUse"
NOME_SCRIPT = "gancio.py"
MATCHER = {
    "claude-code": "Write|Edit|MultiEdit|NotebookEdit|Bash",
    "codex": "Bash|apply_patch",
}
STRUMENTI_FILE = {"write", "edit", "multiedit", "notebookedit", "str_replace_editor"}


class Problema(Exception):
    """Errore controllato di installazione: si stampa ed esce 2."""


def percorso_config(ambiente: str, home: Path | None = None) -> Path:
    if ambiente == "claude-code":
        return (home or Path.home()) / ".claude" / "settings.json"
    if ambiente == "codex":
        if home is not None:
            return home / ".codex" / "hooks.json"
        codex_home = os.environ.get("CODEX_HOME")
        if codex_home:
            return Path(codex_home) / "hooks.json"
        return Path.home() / ".codex" / "hooks.json"
    raise Problema(f"ambiente senza gancio: {ambiente}")


def comando_hook(radice: Path | None = None) -> str:
    base = Path(radice) if radice is not None else RADICE
    script = base / "tools" / NOME_SCRIPT
    interprete = sys.executable or "python3"
    return f'"{interprete}" "{script}"'


def _niega(motivo: str) -> dict:
    return {
        "hookSpecificOutput": {
            "hookEventName": EVENTO,
            "permissionDecision": "deny",
            "permissionDecisionReason": motivo,
        }
    }


def _verificatore(radice: Path, argomenti: list[str]) -> dict | None:
    """Interroga contract_scope.py. None = verificatore assente o risposta non valida."""
    script = radice / "tools" / "contract_scope.py"
    try:
        esito = subprocess.run(
            [sys.executable, str(script), *argomenti],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if esito.returncode not in (0, 1):
        return None
    try:
        dato = json.loads(esito.stdout)
    except ValueError:
        return None
    if not isinstance(dato, dict) or not isinstance(dato.get("allowed"), bool):
        return None
    return dato


def _verifica_percorso(percorso: str, cwd: str, radice: Path) -> dict | None:
    cammino = Path(percorso)
    if not cammino.is_absolute():
        cammino = Path(cwd) / cammino
    dato = _verificatore(
        radice, ["check", str(cammino), "--root", str(radice), "--json"]
    )
    if dato is None:
        return _niega(
            "Il verificatore contract_scope.py non ha risposto o ha risposto male: "
            "senza risposta la scrittura e' negata (fail-closed)."
        )
    if dato["allowed"]:
        return None
    motivo = str(dato.get("reason") or "scrittura fuori dai contract attivi")
    return _niega(motivo)


def _verifica_comando(comando: str, cwd: str, radice: Path) -> dict | None:
    dato = _verificatore(
        radice,
        ["check-command", comando, "--cwd", cwd, "--root", str(radice), "--json"],
    )
    if dato is None:
        return _niega(
            "Il verificatore contract_scope.py non ha risposto o ha risposto male: "
            "senza risposta il comando e' negato (fail-closed)."
        )
    if dato["allowed"]:
        return None
    motivo = str(dato.get("reason") or "comando fuori dai contract attivi")
    return _niega(motivo)


def _percorsi_da_patch(testo: str) -> list[str]:
    percorsi: list[str] = []
    for riga in testo.splitlines():
        corrispondenza = re.match(
            r"^\*\*\*\s+(?:Add File|Update File|Delete File|Move to):\s*(.+?)\s*$",
            riga,
        )
        if corrispondenza:
            percorso = corrispondenza.group(1)
            if percorso not in percorsi:
                percorsi.append(percorso)
    return percorsi


def valuta(evento: dict, radice: Path | None = None) -> dict:
    """Decide su un evento PreToolUse. Dizionario vuoto = lascia passare."""
    if not isinstance(evento, dict):
        return _niega("gancio: evento non valido")
    base = Path(radice) if radice is not None else RADICE
    strumento = evento.get("tool_name")
    if not isinstance(strumento, str) or not strumento.strip():
        return {}
    nome = strumento.strip().lower()
    dati = evento.get("tool_input")
    if not isinstance(dati, dict):
        dati = {}
    cwd = evento.get("cwd")
    if not isinstance(cwd, str) or not cwd.strip():
        cwd = os.getcwd()

    if nome in STRUMENTI_FILE:
        percorso = (
            dati.get("file_path")
            or dati.get("notebook_path")
            or dati.get("path")
        )
        if not isinstance(percorso, str) or not percorso.strip():
            return _niega(
                f"{strumento}: non trovo il percorso del file nel tool_input: "
                "senza percorso la scrittura e' negata."
            )
        return _verifica_percorso(percorso, cwd, base) or {}

    if nome in ("bash", "shell"):
        comando = dati.get("command")
        if not isinstance(comando, str) or not comando.strip():
            return {}
        return _verifica_comando(comando, cwd, base) or {}

    if nome == "apply_patch":
        patch = dati.get("command")
        if not isinstance(patch, str) and isinstance(dati.get("patch"), str):
            patch = dati["patch"]
        if not isinstance(patch, str) or not patch.strip():
            return _niega("apply_patch: manca il contenuto del patch: non posso verificare.")
        percorsi = _percorsi_da_patch(patch)
        if not percorsi:
            return _niega(
                "apply_patch: nessun percorso riconoscibile nel patch: "
                "senza percorsi la modifica e' negata."
            )
        for percorso in percorsi:
            negazione = _verifica_percorso(percorso, cwd, base)
            if negazione is not None:
                return negazione
        return {}

    return {}


def _leggi_config(percorso: Path, *, crea: bool) -> dict:
    if not percorso.is_file():
        return {} if crea else {}
    try:
        dato = json.loads(percorso.read_text(encoding="utf-8"))
    except (OSError, ValueError) as errore:
        raise Problema(
            f"non tocco {percorso}: non e' JSON valido ({errore})"
        ) from errore
    if not isinstance(dato, dict):
        raise Problema(f"non tocco {percorso}: il contenuto non e' un oggetto JSON")
    return dato


def _scrivi_config(percorso: Path, dato: dict) -> None:
    percorso.parent.mkdir(parents=True, exist_ok=True)
    temporaneo = percorso.with_name(percorso.name + f".tmp-{os.getpid()}")
    try:
        temporaneo.write_text(
            json.dumps(dato, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        os.replace(temporaneo, percorso)
    finally:
        if temporaneo.exists():
            temporaneo.unlink()


def _gruppo(ambiente: str, comando: str) -> dict:
    gestore: dict = {"type": "command", "command": comando}
    if ambiente == "codex":
        gestore["timeout"] = 30
        gestore["statusMessage"] = "Verifico il contract"
    return {"matcher": MATCHER[ambiente], "hooks": [gestore]}


def _nostro(comando: object) -> bool:
    return isinstance(comando, str) and NOME_SCRIPT in comando


def _cerca_nostro(dato: dict) -> tuple[dict | None, dict | None]:
    """Il primo gruppo e gestore con il nostro comando, se ci sono."""
    hooks = dato.get("hooks")
    if not isinstance(hooks, dict):
        return None, None
    gruppi = hooks.get(EVENTO)
    if not isinstance(gruppi, list):
        return None, None
    for gruppo in gruppi:
        if not isinstance(gruppo, dict):
            continue
        gestori = gruppo.get("hooks")
        if not isinstance(gestori, list):
            continue
        for gestore in gestori:
            if isinstance(gestore, dict) and _nostro(gestore.get("command")):
                return gruppo, gestore
    return None, None


def installa(
    ambiente: str,
    *,
    home: Path | None = None,
    radice: Path | None = None,
    asciutto: bool = False,
) -> str:
    percorso = percorso_config(ambiente, home)
    comando = comando_hook(radice)
    try:
        dato = _leggi_config(percorso, crea=not asciutto)
    except Problema as errore:
        return str(errore)

    gruppo, gestore = _cerca_nostro(dato)
    if gruppo is not None and gestore is not None:
        if gestore.get("command") == comando:
            return "gia' a posto"
        if asciutto:
            return f"da aggiornare: il percorso del gancio punta a un'altra sede ({percorso})"
        gestore["command"] = comando
        _scrivi_config(percorso, dato)
        return "aggiornato: il percorso del gancio puntava a un'altra sede"

    if asciutto:
        return f"da aggiungere in {percorso}"

    hooks = dato.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        return f"non tocco {percorso}: il campo hooks non e' un oggetto"
    gruppi = hooks.setdefault(EVENTO, [])
    if not isinstance(gruppi, list):
        return f"non tocco {percorso}: hooks.{EVENTO} non e' una lista"
    if ambiente == "codex" and "description" not in dato:
        dato["description"] = "Gancio AAP: il cancello dei contract prima dei tool"
    gruppi.append(_gruppo(ambiente, comando))
    _scrivi_config(percorso, dato)
    nota = ""
    if ambiente == "codex":
        nota = " (in Codex il gancio va fidato con /hooks prima che parta)"
    return f"montato: {percorso}{nota}"


def disinstalla(ambiente: str, *, home: Path | None = None) -> str:
    percorso = percorso_config(ambiente, home)
    if not percorso.is_file():
        return "non c'era"
    try:
        dato = _leggi_config(percorso, crea=False)
    except Problema as errore:
        return str(errore)

    hooks = dato.get("hooks")
    if not isinstance(hooks, dict):
        return "non c'era"
    gruppi = hooks.get(EVENTO)
    if not isinstance(gruppi, list):
        return "non c'era"

    tolti = False
    rimasti: list = []
    for gruppo in gruppi:
        if isinstance(gruppo, dict) and isinstance(gruppo.get("hooks"), list):
            gestori = []
            for gestore in gruppo["hooks"]:
                if isinstance(gestore, dict) and _nostro(gestore.get("command")):
                    tolti = True
                    continue
                gestori.append(gestore)
            if not gestori:
                continue
            gruppo["hooks"] = gestori
        rimasti.append(gruppo)

    if not tolti:
        return "non c'era"

    if rimasti:
        hooks[EVENTO] = rimasti
    else:
        hooks.pop(EVENTO, None)
    if not hooks:
        dato.pop("hooks", None)
    if "description" in dato and dato["description"] == "Gancio AAP: il cancello dei contract prima dei tool":
        dato.pop("description", None)
    _scrivi_config(percorso, dato)
    return "rimosso"


def _modalita_gancio(argomenti: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="gancio.py", description="Il gancio AAP per PreToolUse")
    parser.add_argument("--radice", default=None, help="radice del motore (default: quella dello script)")
    try:
        args = parser.parse_args(argomenti)
    except SystemExit as uscita:
        return int(uscita.code) if isinstance(uscita.code, int) else 2
    try:
        grezzo = sys.stdin.read()
        evento = json.loads(grezzo) if grezzo.strip() else {}
        if not isinstance(evento, dict):
            raise ValueError("l'evento non e' un oggetto JSON")
        uscita = valuta(evento, Path(args.radice) if args.radice else None)
    except Exception as errore:  # noqa: BLE001 - il gancio non deve mai lasciar passare per un errore
        uscita = _niega(f"gancio: input non valido o errore interno: {errore}")
    if uscita:
        print(json.dumps(uscita, ensure_ascii=False))
    return 0


def _modalita_installa(argomenti: list[str], disinstalla_: bool) -> int:
    parser = argparse.ArgumentParser(prog=f"gancio.py {'disinstalla' if disinstalla_ else 'installa'}")
    parser.add_argument("--ambiente", required=True, choices=sorted(MATCHER))
    parser.add_argument("--home", default=None, help="home finta per i test")
    if not disinstalla_:
        parser.add_argument("--radice", default=None, help="radice del motore")
        parser.add_argument("--check", action="store_true", help="verifica senza scrivere")
    try:
        args = parser.parse_args(argomenti)
    except SystemExit as uscita:
        return int(uscita.code) if isinstance(uscita.code, int) else 2
    home = Path(args.home) if args.home else None
    try:
        if disinstalla_:
            esito = disinstalla(args.ambiente, home=home)
        else:
            esito = installa(
                args.ambiente,
                home=home,
                radice=Path(args.radice) if args.radice else None,
                asciutto=args.check,
            )
    except Problema as errore:
        print(f"gancio: {errore}", file=sys.stderr)
        return 2
    print(esito)
    if esito.startswith("non tocco"):
        return 2
    return 0


def main(argv: list[str] | None = None) -> int:
    argomenti = list(argv) if argv is not None else sys.argv[1:]
    if argomenti and argomenti[0] == "installa":
        return _modalita_installa(argomenti[1:], disinstalla_=False)
    if argomenti and argomenti[0] == "disinstalla":
        return _modalita_installa(argomenti[1:], disinstalla_=True)
    return _modalita_gancio(argomenti)


if __name__ == "__main__":
    raise SystemExit(main())
