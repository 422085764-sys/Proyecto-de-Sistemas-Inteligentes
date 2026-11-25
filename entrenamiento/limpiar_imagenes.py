"""
Limpia las fotos sin procesar y las agrupa en una carpeta por planta.

Entrada: "Imagenes antes de procesar/"  (todas las fotos juntas, sin carpetas)
         Cada archivo empieza con su etiqueta y dos guiones bajos:
             <Planta>__<nombre original>      ej. Aloe__P1070372.JPG
         Etiquetas especiales (empiezan con "_"):
             _No_plantas__…      fotos sin plantas  -> se agrupan en la clase No_planta
             _Duplicados__…      copias repetidas   -> se descartan si son idénticas a otra foto
             _Revisar_manual__…  sin planta asignada -> no se agrupan; se listan para revisarlas a mano
Salida:  Imagenes/<Planta>/<nombre original>   (la estructura que usa el entrenamiento)

Uso (desde la carpeta del proyecto):
    python entrenamiento/limpiar_imagenes.py --solo-ver                  # reporta, no copia nada
    python entrenamiento/limpiar_imagenes.py                            # limpia y agrupa en Imagenes/
    python entrenamiento/limpiar_imagenes.py --destino Imagenes_limpias

Limpieza (cada foto rechazada se reporta con su motivo):
- Formato: solo .jpg, .jpeg, .png y .webp.
- Etiqueta: sin "<Planta>__" no se sabe a qué planta pertenece.
- Nombre de la planta: quita acentos y cambia espacios o guiones por "_" (Árbol paraguas -> Arbol_paraguas),
  para que coincida con clase_modelo en data/plantas.json.
- Archivos corruptos o que no son imagen.
- Fotos demasiado pequeñas (lado menor < 224 px, la entrada del modelo).
- Duplicados exactos (mismo contenido aunque tengan otro nombre): se queda la foto etiquetada con planta.

No modifica las fotos: las copia byte por byte (la orientación EXIF se corrige al entrenar).
No borra ni mueve nada, ni en el origen ni en el destino. Si una foto idéntica ya está en el destino, la salta.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image

RAIZ = Path(__file__).resolve().parent.parent
EXT = {".jpg", ".jpeg", ".png", ".webp"}
SEPARADOR = "__"
LADO_MINIMO = 224
CLASES_ESPECIALES = {"_No_plantas": "No_planta"}   # etiqueta especial -> carpeta de destino
SIN_PLANTA = {"_Duplicados", "_Revisar_manual"}     # se revisan, pero no se agrupan


def normalizar_planta(nombre: str) -> str:
    """'Árbol paraguas' -> 'Arbol_paraguas'; conserva mayúsculas y minúsculas."""
    nombre = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode()
    nombre = re.sub(r"[\s\-]+", "_", nombre.strip())
    return re.sub(r"[^A-Za-z0-9_]", "", nombre).strip("_")


def md5(ruta: Path) -> str:
    return hashlib.md5(ruta.read_bytes()).hexdigest()


def revisar_imagen(ruta: Path) -> str | None:
    """Regresa el motivo de rechazo, o None si la imagen sirve."""
    try:
        with Image.open(ruta) as im:
            im.verify()                     # estructura del archivo
        with Image.open(ruta) as im:
            im.load()                       # que los píxeles se puedan leer completos
            if min(im.size) < LADO_MINIMO:
                return f"pequeña ({im.width}x{im.height})"
    except Exception as e:
        return f"corrupta ({type(e).__name__})"
    return None


def etiqueta_de(archivo: Path) -> tuple[str, str]:
    """('Aloe', 'P1070372.JPG'), o ('', nombre) si el archivo no trae etiqueta."""
    if SEPARADOR not in archivo.name:
        return "", archivo.name
    etiqueta, nombre = archivo.name.split(SEPARADOR, 1)
    return etiqueta, nombre


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--origen", default=str(RAIZ / "Imagenes antes de procesar"))
    ap.add_argument("--destino", default=str(RAIZ / "Imagenes"))
    ap.add_argument("--solo-ver", action="store_true", help="no copia nada, solo reporta")
    args = ap.parse_args()
    origen, destino = Path(args.origen), Path(args.destino)

    # Primero las fotos con planta, luego las especiales: así, ante un duplicado, se conserva la etiquetada.
    archivos = sorted(origen.iterdir(), key=lambda f: (etiqueta_de(f)[0] in SIN_PLANTA, f.name))

    rechazos: list[tuple[str, str]] = []
    por_revisar: list[str] = []
    vistos: dict[str, str] = {}                        # md5 -> primer archivo con ese contenido
    por_planta: dict[str, int] = defaultdict(int)
    copiadas = ya_estaban = 0

    for f in archivos:
        if f.is_dir():
            rechazos.append((f.name, "es una carpeta: el origen debe tener solo archivos"))
            continue
        if f.suffix.lower() not in EXT:
            rechazos.append((f.name, f"formato no válido ({f.suffix or 'sin extensión'})"))
            continue
        etiqueta, nombre = etiqueta_de(f)
        if not etiqueta or not nombre:
            rechazos.append((f.name, f"sin etiqueta: el nombre debe empezar con <Planta>{SEPARADOR}"))
            continue
        motivo = revisar_imagen(f)
        if motivo:
            rechazos.append((f.name, motivo))
            continue
        h = md5(f)
        if h in vistos:
            rechazos.append((f.name, f"duplicada de {vistos[h]}"))
            continue
        vistos[h] = f.name
        if etiqueta in SIN_PLANTA:
            por_revisar.append(f.name)                 # foto válida, pero no se sabe qué planta es
            continue

        planta = CLASES_ESPECIALES.get(etiqueta) or normalizar_planta(etiqueta)
        salida = destino / planta / nombre
        if salida.exists():
            if md5(salida) == h:
                ya_estaban += 1
                por_planta[planta] += 1
                continue
            base, ext, k = salida.stem, salida.suffix, 2   # mismo nombre, otra foto: no se sobrescribe
            while salida.exists():
                salida = salida.with_name(f"{base}_{k}{ext}")
                k += 1
        if not args.solo_ver:
            salida.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, salida)
        copiadas += 1
        por_planta[planta] += 1

    print(f"Origen:  {origen}\nDestino: {destino}" + ("   (solo ver: no se copió nada)" if args.solo_ver else ""))
    print(f"Archivos revisados: {len(archivos)}")
    print(f"\nAgrupadas: {sum(por_planta.values())} fotos en {len(por_planta)} carpetas "
          f"({copiadas} {'por copiar' if args.solo_ver else 'copiadas'}, {ya_estaban} ya estaban en el destino)")
    for planta, n in sorted(por_planta.items()):
        print(f"  {n:4d}  {planta}")
    print(f"\nPor revisar a mano (válidas, sin planta asignada): {len(por_revisar)}")
    print(f"\nRechazadas: {len(rechazos)}")
    for motivo, n in Counter(m.split(" (")[0].split(" de ")[0] for _, m in rechazos).most_common():
        print(f"  {n:4d}  {motivo}")
    for nombre, motivo in rechazos:
        if not motivo.startswith("duplicada"):
            print(f"    - {nombre}: {motivo}")


if __name__ == "__main__":
    main()
