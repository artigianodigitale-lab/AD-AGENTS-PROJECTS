#!/usr/bin/env python3
"""Verifica automatica della macchina (ENG-006).

    python3 tests/ci.py            # profilo veloce: quello che gira prima di un commit
    python3 tests/ci.py --full     # profilo completo: anche la suite storica e l'albero
    python3 tests/ci.py --matrice  # profilo portabile: i controlli che girano su Windows/macOS/Linux
    python3 tests/ci.py --json     # esito strutturato, per i ganci e per un remoto

Perche' esiste. I controlli deterministici della macchina — registri, coerenza,
contract, suite — esistevano gia' (~490 controlli) ma nessuno li eseguiva
automaticamente: dipendevano dalla disciplina di chi lavora, e la disciplina e'
fallita tre volte in un giorno (`ERR-0057`). Questo comando li mette in fila, con un
solo esito: **se e' rosso, il commit non parte**.

Cosa NON e'. Non e' un Quality Gate: prova i programmi, non giudica il lavoro. Il
giudizio su un artefatto resta a un revisore indipendente, con la sua evidenza. E
non e' una garanzia sul comportamento dell'agente: quella e' `tools/comportamento.py`.

Esito: 0 tutto verde · 1 un controllo obbligatorio e' fallito · 2 uso sbagliato.

Eccezioni dichiarate (non nascoste):
  - la suite storica `tools/tests/test_ad_org.py` puo' fermarsi su un debito gia'
    dichiarato nel registro drift (`DRIFT-023`: la suite si aspetta il mondo reale,
    cioe' i progetti numerati accanto al motore, e in una copia vergine non ci sono).
    Il rosso e' riconosciuto e riportato, non nascosto; qualunque ALTRO guasto si';
  - il controllo dell'albero e' INFORMATIVO: il testimone e' una fotografia e
    invecchia per progetto fra un gate e l'altro, quindi non blocca un commit.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
PY = sys.executable


@dataclass
class Controllo:
    """Un controllo dichiarato: un nome, un comando, e che tipo di esito e'."""

    nome: str
    comando: list[str]
    tipo: str = "obbligatorio"  # obbligatorio | informativo | eccezione
    nota: str = ""



@dataclass
class Esito:
    """Cosa e' successo a un controllo."""

    controllo: Controllo
    codice: int
    testo: str
    secondi: float
    stato: str = ""  # ok | fallito | noto | informativo
    dettaglio: str = field(default="")


def contratti_attivi() -> list[Path]:
    """I contract davvero attivi: chiusi e **scaduti** sono storia (DRIFT-027, ERR-0077).

    Il lettore e' quello unico (`ad_scope.iter_registro`): con `rglob` non si vedevano i
    contract dietro i collegamenti (`ERR-0076`). E un permesso con `expires` passato non
    copre piu' niente: contarlo «attivo» faceva fallire la verifica per un contratto che
    il cancello aveva gia' scartato (`ADMF-081`, scaduto il 2026-10-26).
    """
    import yaml

    sys.path.insert(0, str(ROOT / "tools"))
    import ad_scope

    from datetime import UTC, datetime

    attivi: list[Path] = []
    for percorso in ad_scope.iter_registro(ROOT / "contratti"):
        if percorso.name.startswith("_"):
            continue
        try:
            dati = yaml.safe_load(percorso.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - un contract illeggibile lo dira' il validatore
            attivi.append(percorso)
            continue
        if not isinstance(dati, dict) or str(dati.get("status", "")).strip().lower() not in (
            "active", "attivo", "approvato"
        ):
            continue
        quando = ad_scope.momento_scadenza(dati.get("expires"))
        if quando is not None and quando < datetime.now(UTC):
            continue  # scaduto: non copre piu' niente
        attivi.append(percorso)
    return attivi


def _esegui(comando: list[str]) -> tuple[int, str]:
    """Run one command and return (exit code, combined output)."""
    try:
        esito = subprocess.run(
            comando, cwd=str(ROOT), capture_output=True, text=True, timeout=900
        )
        return esito.returncode, (esito.stdout + esito.stderr)
    except subprocess.TimeoutExpired:
        return 124, f"tempo scaduto: {' '.join(comando)}"
    except OSError as errore:
        return 127, f"non eseguibile: {errore}"


#: I controlli che **non** possono girare insieme agli altri.
#:
#: Dichiarato, non dedotto: un test che scrive in una cartella condivisa (`~/.dsh`, i profili
#: DSH, l'albero del repository) e uno che la legge, eseguiti insieme, danno un rosso che non
#: esiste — o un verde che non esiste. Il difetto peggiore della corsa critica non e' il
#: fallimento, e' il risultato che sembra vero.
#:
#: Misurato l'11 dicembre 2026: `test-stato-sigillo` non scrive niente (57s di sola lettura) e
#: `test-sicurezza`, `test-crawler`, `test-mcp` scrivono solo in cartelle temporanee. Questi
#: possono correre insieme. Quelli qui sotto toccano l'ambiente e restano da soli.
CONTROLLI_SOLO: frozenset[str] = frozenset(
    {
        "test-setup",      # monta e smonta il plugin nei profili DSH (~/.dsh)
        "test-install",    # installa in una HOME finta ma tocca i percorsi veri
        "test-init",       # crea un motore nuovo
        "test-importa",    # importa progetti
        "test-arti",       # lancia il plugin del cancello, che scrive il suo stato
        "test-sandbox",    # bubblewrap: monta filesystem
        # `test-sicurezza` esegue la baseline vera, che accende **anche lei** bubblewrap per
        # provare che la rete e' spenta. Misurato l'11 dicembre 2026: in coppia con
        # `test-sandbox` la sicurezza esce rossa mentre da sola e' verde — due sandbox
        # insieme non sono due prove, sono un guasto che sembra una prova. Non basta che
        # `test-sandbox` sia «solo»: la sicurezza va messa li' accanto, perche' e' l'altra
        # meta' della stessa risorsa.
        "test-sicurezza",
    }
)

#: Quanti controlli insieme. Si lascia un core libero: la batteria non deve rendere la
#: macchina inutilizzabile mentre gira, altrimenti ogni chat la sente.
#:
#: `DSH_CI_OPERAI` lo sovrascrive — serve a misurare il guadagno vero, e a ridurlo a 1 se
#: qualcosa si pestano i piedi su una macchina diversa da questa.
OPERAI_PREDEFINITI = 4


def _operai() -> int:
    grezzo = os.environ.get("DSH_CI_OPERAI", "").strip()
    if grezzo.isdigit() and int(grezzo) >= 1:
        return int(grezzo)
    core = os.cpu_count() or 2
    return max(1, min(OPERAI_PREDEFINITI, core - 1))


#: I controlli che leggono la MACCHINA: progetti, profilo DSH, client MCP, registri gia'
#: usati. Su un kit appena scaricato non hanno niente da leggere: non sono rossi per un
#: difetto del codice, e il profilo ``kit`` li dichiara invece di eseguirli (DEC-0127).
#: Sono gli stessi che la copia nuda del rilascio mostrava rossi (DRIFT-039/DEC-0126).
CONTROLLI_AMBIENTE: frozenset[str] = frozenset(
    {
        "test-mcp",
        "test-100-aap",
        "test-arti",
        "test-sandbox",
        "test-prodotti",
    }
)

#: I controlli che girano su Windows, macOS e Linux senza strumenti esterni: solo Python
#: (piu' PyYAML, gia' dipendenza del motore), niente bubblewrap, niente node, niente
#: profili DSH. E' il profilo che la CI matrix GitHub esegue su ubuntu-latest,
#: windows-latest, macos-latest e macos-15-intel (ENG-078).
CONTROLLI_MATRICE: frozenset[str] = frozenset(
    {
        "test-verdict",
        "test-esca",
        "test-nonfidato",
        "test-consumo",
        "test-skill-lint",
        "test-ci-matrice",
        "test-impronte",
        "test-span",
        "test-memoria-bench",
        "test-gancio",
    }
)


def controlli_fast() -> list[Controllo]:
    """The checks that run before every commit."""
    elenco = [
        Controllo(
            "gate-aperto",
            [PY, str(ROOT / "tests" / "gate_kit.py"), "scan"],
            nota="nessun contract chiuso con il gate ancora aperto",
        ),
        Controllo("coerenza", [PY, str(TOOLS / "coherence.py")]),
        # Il costo del prefisso stabile: quanto paga ogni sessione, e se il testo
        # dinamico sta in fondo (dove non rompe la cache). GOV-018, punti A e B.
        Controllo("prefisso", [PY, str(TOOLS / "prefisso.py")]),
        Controllo("drift", [PY, str(TOOLS / "drift.py"), "check"]),
        Controllo("verbali", [PY, str(TOOLS / "verbali.py"), "check"]),
        Controllo("errori", [PY, str(TOOLS / "errori.py"), "check"]),
        Controllo("test-evidenza", [PY, str(TOOLS / "tests" / "test_evidenza.py")]),
        Controllo("test-mcp", [PY, str(TOOLS / "tests" / "test_ad_mcp.py")]),
        Controllo("test-install", [PY, str(TOOLS / "tests" / "test_ad_install.py")]),
        # GOV-024 criterio 6: il montaggio del cancello, con il caso negativo. Due
        # revisori hanno trovato che questo test non esisteva.
        Controllo("test-setup", [PY, str(TOOLS / "tests" / "test_setup.py")]),
        # GOV-020: l'inizializzatore costruisce un motore, non sovrascrive, e verifica.
        Controllo("test-init", [PY, str(TOOLS / "tests" / "test_init.py")]),
        # GOV-027: importare un progetto da un altro motore, trattandolo come nuovo.
        Controllo("test-importa", [PY, str(TOOLS / "tests" / "test_importa.py")]),
        Controllo("test-100-aap", [PY, str(TOOLS / "tests" / "test_100_aap.py")]),
        # GOV-029: l'accensione torna indietro, e due motori non si sovrappongono.
        Controllo("test-reversibilita", [PY, str(TOOLS / "tests" / "test_reversibilita.py")]),
        # GOV-023: un cervello, molti arti — i percorsi si risolvono dove si lavora.
        Controllo("test-arti", [PY, str(TOOLS / "tests" / "test_arti.py")]),
        # GOV-031: gli id non si scontrano, nemmeno con dieci sessioni.
        Controllo("test-id-atomici", [PY, str(TOOLS / "tests" / "test_id_atomici.py")]),
        # M2 (DEC-0112): l'eval di iniezione sui controlli morde.
        Controllo("test-redteam", [PY, str(TOOLS / "tests" / "test_redteam.py")]),
        # M2: la sandbox fa quello che dichiara (skip dichiarato se bwrap manca).
        Controllo("test-sandbox", [PY, str(TOOLS / "tests" / "test_sandbox.py")]),
        # M2: la baseline di sicurezza misura, e le sue difese mordono.
        Controllo("test-sicurezza", [PY, str(TOOLS / "tests" / "test_sicurezza.py")]),
        # ENG-043: il validatore non produce REJECT falsi (db/sandbox, --evidence ripetuto).
        Controllo("test-verdict", [PY, str(TOOLS / "tests" / "test_verdict.py")]),
        # M3 (DEC-0113): il crawler legge dentro le regole (robots, dedup, SSRF, 1.000 pagine locali).
        Controllo("test-crawler", [PY, str(TOOLS / "tests" / "test_crawler.py")]),
        # M3b (DEC-0114): Code Mode — 2 tool, sandbox, sola lettura, misura onesta.
        Controllo("test-codice", [PY, str(TOOLS / "tests" / "test_codice.py")]),
        # M4 (DEC-0116): la memoria con provenienza e la cache verificabile.
        Controllo("test-memoria", [PY, str(TOOLS / "tests" / "test_memoria.py")]),
        Controllo("test-cache", [PY, str(TOOLS / "tests" / "test_cache.py")]),
        # ENG-064/065/069: i tre strumenti che il 2026-12-11 hanno aggiunto un modo nuovo di
        # non pagare token — il lookup prima del modello, lo sforzo scelto invece del default,
        # e la memoria di cosa e' cambiato. I loro test esistevano ma **non erano nella
        # batteria**: passavano solo se qualcuno si ricordava di lanciarli, che e' la stessa
        # cosa di non averli.
        Controllo("test-engram", [PY, str(TOOLS / "tests" / "test_engram.py")]),
        Controllo("test-sforzo", [PY, str(TOOLS / "tests" / "test_sforzo.py")]),
        Controllo("test-rinnova", [PY, str(TOOLS / "tests" / "test_rinnova.py")]),
        # ENG-073 (ondata 1): le esche — registro canary, ricerca, trip.
        Controllo("test-esca", [PY, str(TOOLS / "tests" / "test_esca.py")]),
        # ENG-075 (ondata 3): i contenuti non fidati si puliscono e si dichiarano.
        Controllo("test-nonfidato", [PY, str(TOOLS / "tests" / "test_nonfidato.py")]),
        # ENG-076 (ondata 4): il consumo dei token e la quota di cache dalle sessioni DSH.
        Controllo("test-consumo", [PY, str(TOOLS / "tests" / "test_consumo.py")]),
        # ENG-077 (ondata 7): il linter deterministico della forma delle skill.
        Controllo("test-skill-lint", [PY, str(TOOLS / "tests" / "test_skill_lint.py")]),
        # ENG-078 (ondata 6): il workflow della CI matrix dichiara i 4 sistemi giusti.
        Controllo("test-ci-matrice", [PY, str(TOOLS / "tests" / "test_ci_matrice.py")]),
        # ENG-079 (ondata 8): impronte SHA-256 stabili e verifica dei manifest.
        Controllo("test-impronte", [PY, str(TOOLS / "tests" / "test_impronte.py")]),
        # ENG-080 (ondata 9): span per turno/passo e banco di prova della memoria.
        Controllo("test-span", [PY, str(TOOLS / "tests" / "test_span.py")]),
        Controllo("test-memoria-bench", [PY, str(TOOLS / "tests" / "test_memoria_bench.py")]),
        # ENG-081: il gancio PreToolUse per Claude Code e Codex.
        Controllo("test-gancio", [PY, str(TOOLS / "tests" / "test_gancio.py")]),
        Controllo("test-progetto-local", [PY, str(TOOLS / "tests" / "test_progetto_local.py")]),
        # M5 (DEC-0117): la build incrementale salta cio' che non e' cambiato.
        Controllo("test-build", [PY, str(TOOLS / "tests" / "test_build.py")]),
        # M6 (DEC-0118): il flight recorder misura l'apprendimento e le regressioni.
        Controllo("test-traiettorie", [PY, str(TOOLS / "tests" / "test_traiettorie.py")]),
        # M7 (DEC-0119): la tela business verificabile (struttura, fonti, assunzioni).
        Controllo("test-business", [PY, str(TOOLS / "tests" / "test_business.py")]),
        # M8 (DEC-0121): le sei guardie dei debiti ALTA.
        Controllo("test-verita-gate", [PY, str(TOOLS / "tests" / "test_verita_del_gate.py")]),
        Controllo("test-verbali-immutabili", [PY, str(TOOLS / "tests" / "test_verbali_immutabili.py")]),
        Controllo("test-ricerca-troncamento", [PY, str(TOOLS / "tests" / "test_ricerca_troncamento.py")]),
        Controllo("test-percorsi-nuovi", [PY, str(TOOLS / "tests" / "test_percorsi_nuovi.py")]),
        # M9 (DEC-0122): le guardie del motore.
        Controllo("test-stato-sigillo", [PY, str(TOOLS / "tests" / "test_stato_sigillo.py")]),
        Controllo("test-blueprint-stati", [PY, str(TOOLS / "tests" / "test_blueprint_stati.py")]),
        Controllo("test-prodotti", [PY, str(TOOLS / "tests" / "test_prodotti.py")]),
        Controllo("test-milestone-guardie", [PY, str(TOOLS / "tests" / "test_milestone_guardie.py")]),
        # M10 lotto A (DEC-0123): guardie di registro e gate.
        Controllo("test-m10-lotto-a", [PY, str(TOOLS / "tests" / "test_m10_lotto_a.py")]),
        Controllo("test-m10-lotto-b", [PY, str(TOOLS / "tests" / "test_m10_lotto_b.py")]),
        # DEC-0127: il profilo «kit» dichiara i controlli ambiente e non li esegue.
        Controllo("test-ci-kit", [PY, str(TOOLS / "tests" / "test_ci_kit.py")]),
        Controllo("test-version", [PY, str(ROOT / "tests" / "test_version_file.py")]),
        Controllo("test-banco", [PY, str(ROOT / "tests" / "test_banco.py")]),
    ]
    for contratto in contratti_attivi():
        elenco.append(
            Controllo(
                f"contract {contratto.stem}",
                [PY, str(TOOLS / "validate_contract.py"), str(contratto)],
            )
        )
    return elenco


def controlli_full() -> list[Controllo]:
    """The checks that run before a push: the fast ones plus the heavy profiles."""
    elenco = controlli_fast()
    elenco += [
        # Impronte dei documenti normativi: OBBLIGATORIO, senza eccezioni.
        # DRIFT-028 e' stata chiusa con DEC-0061 e lo snapshot e' riallineato: una
        # modifica a un documento normativo ora e' un guasto vero, non una
        # tolleranza da configurare.
        Controllo(
            "test-memoria",
            [PY, str(ROOT / "tests" / "test_strategic_memory.py")],
            nota="impronte dei documenti normativi",
        ),
        Controllo("test-ci", [PY, str(ROOT / "tests" / "test_ci.py")]),
        Controllo("test-gate-kit", [PY, str(ROOT / "tests" / "test_gate_kit.py")]),
        # Gli exit code normativi (DEC-0105): 0/1/2/3 distinti, e il CLI li restituisce.
        Controllo("test-gate-exit", [PY, str(ROOT / "tests" / "test_gate_kit_exit.py")]),
        # Il modello dei finding (DEC-0106): una severita' si giustifica, non si dichiara.
        Controllo("test-finding", [PY, str(TOOLS / "tests" / "test_finding.py")]),
        # Il Decision Engine (DEC-0107): i sette casi di §13, tutti negativi.
        Controllo("test-policy", [PY, str(ROOT / "tests" / "test_gate_policy.py")]),
        # L'attesa si misura sul file (DEC-0108): cinque stati, e «ferma» dice quando
        # interrompere invece di indovinare.
        Controllo("test-attesa", [PY, str(TOOLS / "tests" / "test_attesa.py")]),
        Controllo("test-gate-riapri", [PY, str(ROOT / "tests" / "test_gate_kit_riapri.py")]),
        Controllo(
            "suite-storica",
            [PY, str(TOOLS / "tests" / "test_ad_org.py")],
            tipo="eccezione",
            nota="si ferma su un debito dichiarato (DRIFT-023: la suite si aspetta il mondo, non una copia vergine)",
        ),
        Controllo(
            "albero",
            [PY, str(TOOLS / "verdict.py"), "--tree", "check"],
            tipo="informativo",
            nota="il testimone e' una fotografia: invecchia per progetto",
        ),
    ]
    return elenco


def documenti_divergenti_dal_snapshot() -> set[str]:
    """Return the normative documents that differ from the approved snapshot.

    Si **calcola** confrontando lo snapshot con i file veri, non si legge
    l'output del test: quel test si ferma al PRIMO documento divergente, quindi
    `AGENTS.md` (che viene prima) mascherava ogni altro documento — un difetto
    grave trovato dal gate di ENG-006: la CI restava verde con un documento
    normativo modificato. Qui non c'e' nessun primo: si confrontano tutti.
    """
    sys.path.insert(0, str(ROOT / "tests"))
    import test_strategic_memory as memoria  # noqa: PLC0415 - import locale, serve solo qui

    approvati = memoria.load_documents()
    divergenti: set[str] = set()
    for percorso in memoria.canonical_documents():
        atteso = approvati.get(percorso.name)
        if atteso is None or not percorso.is_file() or memoria.digest(percorso) != atteso:
            divergenti.add(percorso.name)
    return divergenti


def _classifica(controllo: Controllo, codice: int, testo: str) -> Esito:
    """Decide se un controllo e' verde, noto, informativo o fallito."""
    esito = Esito(controllo, codice, testo, 0.0)
    if controllo.tipo == "informativo":
        esito.stato = "informativo"
        esito.dettaglio = "non blocca"
        return esito
    if codice == 0:
        esito.stato = "ok"
        return esito
    if controllo.tipo == "eccezione" and (
        "5. Epsilon" in testo and "FileNotFoundError" in testo
    ):
        # Eccezione DICHIARATA: nella copia distributiva i progetti non ci sono.
        esito.stato = "noto"
        esito.dettaglio = "DRIFT-023: la copia non ha i progetti numerati"
        return esito
    esito.stato = "fallito"
    return esito


def controlli_del_profilo(profilo: str) -> list[Controllo]:
    """I controlli di un profilo: fast (default), kit, full, matrice."""
    if profilo == "kit":
        return [c for c in controlli_fast() if c.nome not in CONTROLLI_AMBIENTE]
    if profilo == "matrice":
        return [c for c in controlli_fast() if c.nome in CONTROLLI_MATRICE]
    if profilo == "full":
        return controlli_full()
    return controlli_fast()


def verifica(
    profilo: str = "fast", runner=_esegui
) -> list[Esito]:
    """Run the declared battery and return one outcome per check."""
    controlli = controlli_del_profilo(profilo)
    # L'ordine degli esiti resta quello dichiarato, anche se l'esecuzione non lo e': chi
    # legge il riepilogo (o il JSON) deve vedere sempre la stessa sequenza, altrimenti un
    # confronto fra due giri diventa un gioco di prestigio.
    esiti: list[Esito | None] = [None] * len(controlli)

    def _uno(indice: int, controllo: Controllo) -> None:
        inizio = time.monotonic()
        codice, testo = runner(controllo.comando)
        esito = _classifica(controllo, codice, testo)
        esito.secondi = time.monotonic() - inizio
        esiti[indice] = esito

    # Prima i controlli che devono stare da soli, uno alla volta: nessun altro sta girando,
    # quindi la promessa «da solo» e' vera per costruzione e non per fortuna.
    for indice, controllo in enumerate(controlli):
        if controllo.nome in CONTROLLI_SOLO:
            _uno(indice, controllo)

    resto = [
        (indice, controllo)
        for indice, controllo in enumerate(controlli)
        if controllo.nome not in CONTROLLI_SOLO
    ]
    if resto:
        operai = _operai()
        if operai == 1:
            for indice, controllo in resto:
                _uno(indice, controllo)
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=operai) as pool:
                incombenze = [pool.submit(_uno, indice, controllo) for indice, controllo in resto]
                for incombenza in incombenze:
                    incombenza.result()

    return [esito for esito in esiti if esito is not None]


def fallimenti(esiti: list[Esito]) -> list[Esito]:
    """Return the checks that must block a commit."""
    return [esito for esito in esiti if esito.stato == "fallito"]


def _stampa(esiti: list[Esito], profilo: str) -> None:
    """Print the human summary."""
    print(f"verifica della macchina · profilo {profilo}")
    if profilo == "kit":
        print()
        print(
            "controlli ambiente dichiarati (non eseguiti su un kit nuovo): "
            + ", ".join(sorted(CONTROLLI_AMBIENTE))
        )
    print()
    print(f"{'controllo':28} {'esito':12} {'tempo':>7}  note")
    for esito in esiti:
        nome = esito.controllo.nome
        tempo = f"{esito.secondi:.1f}s"
        nota = esito.dettaglio or esito.controllo.nota
        print(f"{nome:28} {esito.stato:12} {tempo:>7}  {nota}")
    falliti = fallimenti(esiti)
    print()
    if falliti:
        for esito in falliti:
            print(f"FALLITO  {esito.controllo.nome}")
            coda = "\n".join(esito.testo.strip().splitlines()[-6:])
            print(coda)
            print()
        print(f"verdetto: ROSSO ({len(falliti)} controlli falliti)")
        print()
        # Il modo per tornare indietro, detto subito: `git checkout -- file` non
        # basta se la versione rotta e' gia' nell'index (scoperto provando il
        # rifiuto: il commit non parte, ma la modifica resta staged).
        print("per tornare indietro: git restore --source=HEAD --staged --worktree <file>")
        print("  (git checkout -- <file> non basta: l'index conserva la versione rotta)")
        return
    print(f"verdetto: VERDE ({len(esiti)} controlli, 0 falliti)")


def main(argv: list[str] | None = None) -> int:
    """Entry point."""
    parser = argparse.ArgumentParser(description="Verifica automatica della macchina")
    parser.add_argument("--fast", action="store_true", help="profilo veloce (default)")
    parser.add_argument("--full", action="store_true", help="profilo completo")
    parser.add_argument(
        "--kit",
        action="store_true",
        help="profilo kit: salta i controlli che leggono la macchina (DEC-0127)",
    )
    parser.add_argument(
        "--matrice",
        action="store_true",
        help="profilo matrice: controlli portabili su Windows/macOS/Linux, senza strumenti esterni",
    )
    parser.add_argument("--json", action="store_true", help="esito strutturato")
    args = parser.parse_args(argv)
    scelti = sum(1 for scelto in (args.fast, args.full, args.kit, args.matrice) if scelto)
    if scelti > 1:
        print(
            "ERRORE  scegli un profilo solo: --fast, --full, --kit oppure --matrice",
            file=sys.stderr,
        )
        return 2
    profilo = (
        "full"
        if args.full
        else ("kit" if args.kit else ("matrice" if args.matrice else "fast"))
    )
    esiti = verifica(profilo)
    falliti = fallimenti(esiti)
    if args.json:
        print(
            json.dumps(
                {
                    "profilo": profilo,
                    "verde": not falliti,
                    "saltati": sorted(CONTROLLI_AMBIENTE) if profilo == "kit" else [],
                    "controlli": [
                        {
                            "nome": esito.controllo.nome,
                            "comando": list(esito.controllo.comando),
                            "stato": esito.stato,
                            "codice": esito.codice,
                            "secondi": round(esito.secondi, 2),
                            "dettaglio": esito.dettaglio or esito.controllo.nota,
                        }
                        for esito in esiti
                    ],
                },
                indent=2,
                ensure_ascii=False,
            )
        )
    else:
        _stampa(esiti, profilo)
    return 0 if not falliti else 1


if __name__ == "__main__":
    raise SystemExit(main())
