"""
Revisa la carpeta Imagenes/ antes de entrenar.

Uso (desde la carpeta del proyecto):
    python entrenamiento/revisar_imagenes.py
    python entrenamiento/revisar_imagenes.py --minimo 5 --carpeta Imagenes

Detecta:
- Nombres de carpeta con espacios, acentos o caracteres raros (deben ser [A-Za-z0-9_]).
- Archivos corruptos o que no son imagen, y formatos que no sean jpg/jpeg/png/webp.
- Fotos duplicadas (mismo contenido): WhatsApp suele generar copias "(1)", "(2)".
  Un duplicado que cae en train y en test infla la exactitud, por eso se reporta.
- Tamaños muy pequeños (< 224 px de lado menor) o muy dispares.
- Clases con menos fotos que el mínimo: se reportan como EXCLUIDAS del entrenamiento.

Al final escribe entrenamiento/clases_incluidas.json con las clases que sí se entrenan.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

from PIL import Image

RAIZ = Path(__file__).resolve().parent.parent
EXT_VALIDAS = {".jpg", ".jpeg", ".png", ".webp"}
NOMBRE_VALIDO = re.compile(r"^[A-Za-z0-9_]+$")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--carpeta", default=str(RAIZ / "Imagenes"))
    ap.add_argument("--minimo", type=int, default=5, help="fotos mínimas por clase para entrenarla")
    args = ap.parse_args()
    origen = Path(args.carpeta)

    clases = sorted(d for d in origen.iterdir() if d.is_dir())
    problemas: list[str] = []
    conteo: dict[str, int] = {}
    hashes: dict[str, list[Path]] = defaultdict(list)
    lados_menores: list[int] = []

    for d in clases:
        if not NOMBRE_VALIDO.match(d.name):
            problemas.append(f"[nombre] '{d.name}' tiene espacios, acentos o símbolos")
        validas = 0
        for f in sorted(d.iterdir()):
            if f.is_dir():
                problemas.append(f"[subcarpeta] {f.relative_to(origen)} (se ignora)")
                continue
            if f.suffix.lower() not in EXT_VALIDAS:
                problemas.append(f"[formato] {f.relative_to(origen)}")
                continue
            try:
                with Image.open(f) as im:
                    im.verify()
                with Image.open(f) as im:
                    w, h = im.size
            except Exception as e:
                problemas.append(f"[corrupta] {f.relative_to(origen)}: {e}")
                continue
            if min(w, h) < 224:
                problemas.append(f"[pequeña] {f.relative_to(origen)} ({w}x{h})")
            lados_menores.append(min(w, h))
            hashes[hashlib.md5(f.read_bytes()).hexdigest()].append(f)
            validas += 1
        conteo[d.name] = validas

    duplicados = [fs for fs in hashes.values() if len(fs) > 1]
    for fs in duplicados:
        problemas.append("[duplicado] " + "  ==  ".join(str(f.relative_to(origen)) for f in fs))

    incluidas = sorted(c for c, n in conteo.items() if n >= args.minimo)
    excluidas = sorted((n, c) for c, n in conteo.items() if n < args.minimo)
    total = sum(conteo.values())

    print(f"Carpeta: {origen}")
    print(f"Clases: {len(clases)}   Fotos válidas: {total}")
    if lados_menores:
        print(f"Lado menor de las fotos: mín {min(lados_menores)} px, máx {max(lados_menores)} px")
    print(f"\nINCLUIDAS (>= {args.minimo} fotos): {len(incluidas)} clases, "
          f"{sum(conteo[c] for c in incluidas)} fotos")
    for c in incluidas:
        print(f"  {conteo[c]:4d}  {c}")
    print(f"\nEXCLUIDAS (< {args.minimo} fotos): {len(excluidas)} clases. "
          f"Toma más fotos para incluirlas:")
    for n, c in excluidas:
        print(f"  {n:4d}  {c}   (faltan {args.minimo - n})")
    if incluidas:
        mayor = max(conteo[c] for c in incluidas)
        menor = min(conteo[c] for c in incluidas)
        print(f"\nDesbalance entre incluidas: {mayor} vs {menor} fotos (x{mayor / menor:.1f}). "
              "El script de entrenamiento compensa con pesos por clase.")
    print(f"\nPROBLEMAS ({len(problemas)}):")
    for p in problemas:
        print("  " + p)
    if not problemas:
        print("  ninguno")

    if "No_planta" in conteo:
        n = conteo["No_planta"]
        print(f"\nClase No_planta: {n} fotos" + ("" if n >= 100 else "  (recomendado: 100 o más, muy variadas)"))
    else:
        print("\nAVISO: no existe Imagenes/No_planta/. Sin ella, el modelo siempre responde con alguna planta.")

    salida = RAIZ / "entrenamiento" / "clases_incluidas.json"
    salida.write_text(json.dumps(incluidas, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nLista de clases a entrenar guardada en {salida.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
