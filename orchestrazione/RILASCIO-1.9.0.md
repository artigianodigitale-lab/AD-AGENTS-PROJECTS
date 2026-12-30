# Rilascio 1.9.0 — 2026-12-30

Aggiornamento del kit pubblico: stesse regole, più difese.

- esche e canary (`tools/esca.py`), pulizia dei contenuti non fidati (`tools/nonfidato.py`)
- preflight di accensione nel plugin (`richiediAccensione`) e hook per Claude Code e Codex
  (`tools/gancio.py`, `setup.py --ide claude-code|codex`)
- telemetria token e cache (`tools/consumo.py`), span per turno/passo (`tools/span.py`)
- linter delle skill (`tools/skill_lint.py`), banco della memoria (`tools/memoria_bench.py`)
- impronte SHA-256 (`tools/impronte.py`), profilo `--matrice` e workflow CI multi-sistema
- nessun riferimento a progetti, percorsi o nomi di persona
