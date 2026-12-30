#!/usr/bin/env python3
"""Le impronte: dire se un file o un archivio e' quello che deve essere.

    python3 tools/impronte.py calcola <file|cartella>... [--base DIR] [--json]
    python3 tools/impronte.py verifica <manifest.json> [--base DIR] [--json]

Perche' esiste. Un archivio si scarica, si copia, si rigenera: «e' quello» e' una frase
che va provata. Questo strumento calcola SHA-256 dei file in ordine stabile di percorso,
produce un manifest JSON con un'impronta complessiva (`radice` = SHA-256 delle righe
`sha  percorso`) e sa verificare un manifest: OK, DIVERSO (il contenuto e' cambiato) o
MANCANTE (il file non c'e' piu').

Attenzione a cosa NON e': un'impronta non e' una firma. Dice che un byte e' cambiato,
non chi lo ha cambiato: per la firma serve una chiave. Qui si usa solo hashlib
(libreria standard) e non si modifica nulla: sola lettura.

`--base` e' la cartella a cui i percorsi del manifest sono relativi. Se il manifest la
dichiara, `verifica` la usa; altrimenti vale la cartella da cui si lancia.

Uscita:
    0  fatto / tutte le voci OK
    1  almeno una voce DIVERSO o MANCANTE
    2  uso sbagliato, percorso inesistente, manifest illeggibile
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

SCHEMA = 1


class Problema(Exception):
    """Un errore controllato: si stampa ed esce 2."""


def _sha256_file(percorso: Path) -> tuple[str, int]:
    impronta = hashlib.sha256()
    byte = 0
    try:
        with percorso.open("rb") as file:
            for blocco in iter(lambda: file.read(1024 * 1024), b""):
                impronta.update(blocco)
                byte += len(blocco)
    except OSError as errore:
        raise Problema(f"il file {percorso} non si legge: {errore}")
    return impronta.hexdigest(), byte


def _dentro(percorso: Path, base: Path) -> bool:
    try:
        percorso.resolve().relative_to(base.resolve())
        return True
    except ValueError:
        return False


def _file_di(percorso: Path) -> list[Path]:
    if percorso.is_file():
        return [percorso]
    if percorso.is_dir():
        elenco = [p for p in percorso.rglob("*") if p.is_file() and not p.is_symlink()]
        return sorted(elenco, key=lambda p: p.relative_to(percorso).as_posix())
    raise Problema(f"percorso inesistente: {percorso}")


def _voci(percorsi: list[Path], base: Path | None) -> list[tuple[str, Path]]:
    trovate: dict[str, Path] = {}
    for grezzo in percorsi:
        percorso = Path(grezzo)
        for file in _file_di(percorso):
            if base is not None:
                if not _dentro(file, base):
                    raise Problema(f"{file} e' fuori dalla base {base}")
                nome = file.resolve().relative_to(Path(base).resolve()).as_posix()
            elif file == percorso:
                nome = percorso.as_posix()
            else:
                nome = (Path(percorso.name) / file.relative_to(percorso)).as_posix()
            trovate[nome] = file
    return sorted(trovate.items())


def calcola(percorsi: list[Path], base: Path | None = None) -> dict:
    """Le impronte dei file, in ordine stabile, con la radice complessiva."""
    voci = []
    for nome, file in _voci(percorsi, base):
        sha, byte = _sha256_file(file)
        voci.append({"percorso": nome, "sha256": sha, "byte": byte})
    righe = "".join(f"{voce['sha256']}  {voce['percorso']}\n" for voce in voci)
    radice = hashlib.sha256(righe.encode("utf-8")).hexdigest()
    return {
        "schema": SCHEMA,
        "base": str(Path(base).resolve()) if base is not None else "",
        "impronte": voci,
        "radice": radice,
    }


def verifica(manifest: dict, base: Path | None = None) -> dict:
    """Confronta un manifest con i file veri: OK, DIVERSO o MANCANTE per ogni voce."""
    if not isinstance(manifest, dict) or not isinstance(manifest.get("impronte"), list):
        raise Problema("manifest senza impronte")
    if base is None:
        dichiarata = manifest.get("base") or ""
        base = Path(dichiarata) if dichiarata else Path(".")
    base = Path(base)
    voci = []
    diversi = 0
    mancanti = 0
    for voce in manifest["impronte"]:
        if (
            not isinstance(voce, dict)
            or not isinstance(voce.get("percorso"), str)
            or not isinstance(voce.get("sha256"), str)
        ):
            raise Problema("voce del manifest senza percorso o sha256")
        percorso = base / voce["percorso"]
        if not percorso.is_file():
            voci.append(
                {
                    "percorso": voce["percorso"],
                    "esito": "MANCANTE",
                    "atteso": voce["sha256"],
                    "trovato": "",
                }
            )
            mancanti += 1
            continue
        trovato, _byte = _sha256_file(percorso)
        esito = "OK" if trovato == voce["sha256"] else "DIVERSO"
        if esito == "DIVERSO":
            diversi += 1
        voci.append(
            {
                "percorso": voce["percorso"],
                "esito": esito,
                "atteso": voce["sha256"],
                "trovato": trovato,
            }
        )
    return {
        "schema": SCHEMA,
        "esito": "VERDE" if diversi == 0 and mancanti == 0 else "ROSSO",
        "base": str(base),
        "voci": voci,
        "diversi": diversi,
        "mancanti": mancanti,
    }


def main(argv: list[str] | None = None) -> int:
    argomenti = argv if argv is not None else sys.argv[1:]
    parser = argparse.ArgumentParser(prog="impronte.py", description="Impronte SHA-256 di file e cartelle")
    sotto = parser.add_subparsers(dest="comando", required=True)

    calcola_cmd = sotto.add_parser("calcola", help="calcola le impronte")
    calcola_cmd.add_argument("percorsi", nargs="+", help="file o cartelle")
    calcola_cmd.add_argument("--base", help="cartella a cui i percorsi sono relativi")
    calcola_cmd.add_argument("--json", action="store_true", help="uscita JSON")

    verifica_cmd = sotto.add_parser("verifica", help="verifica un manifest")
    verifica_cmd.add_argument("manifest", help="file JSON del manifest")
    verifica_cmd.add_argument("--base", help="cartella base (se il manifest non la dichiara)")
    verifica_cmd.add_argument("--json", action="store_true", help="uscita JSON")

    try:
        args = parser.parse_args(argomenti)
    except SystemExit as uscita:
        return int(uscita.code) if isinstance(uscita.code, int) else 2

    try:
        if args.comando == "calcola":
            base = Path(args.base) if args.base else None
            risultato = calcola([Path(p) for p in args.percorsi], base)
            if args.json:
                print(json.dumps(risultato, ensure_ascii=False, indent=2))
                return 0
            for voce in risultato["impronte"]:
                print(f"{voce['sha256']}  {voce['percorso']}")
            print(f"radice: {risultato['radice']}")
            return 0

        if args.comando == "verifica":
            percorso = Path(args.manifest)
            try:
                manifest = json.loads(percorso.read_text(encoding="utf-8"))
            except (OSError, ValueError) as errore:
                raise Problema(f"il manifest {percorso} non si legge: {errore}")
            base = Path(args.base) if args.base else None
            risultato = verifica(manifest, base)
            if args.json:
                print(json.dumps(risultato, ensure_ascii=False, indent=2))
            else:
                for voce in risultato["voci"]:
                    print(f"{voce['esito']:9} {voce['percorso']}")
                if risultato["esito"] == "VERDE":
                    print(f"esito: VERDE ({len(risultato['voci'])} voci)")
                else:
                    print(
                        f"esito: ROSSO ({risultato['diversi']} diversi, "
                        f"{risultato['mancanti']} mancanti)"
                    )
            return 0 if risultato["esito"] == "VERDE" else 1

        raise Problema(f"comando sconosciuto: {args.comando}")
    except Problema as errore:
        print(f"impronte: {errore}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
