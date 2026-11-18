"""
Completa las plantas con pocas fotos descargando imágenes de iNaturalist.

Uso (desde la carpeta del proyecto):
    python entrenamiento/descargar_inaturalist.py               # clases con < 5 fotos, hasta 10
    python entrenamiento/descargar_inaturalist.py --meta 15      # hasta 15 fotos
    python entrenamiento/descargar_inaturalist.py --clases Boj Vinca
    python entrenamiento/descargar_inaturalist.py --solo-ver     # muestra qué haría, sin descargar

Reglas:
- Solo fotos con licencia libre que permite reutilizar: CC0, CC-BY y CC-BY-SA.
  Los créditos (autor, licencia, enlace) quedan en Imagenes/CREDITOS_INATURALIST.csv.
- Una foto por observación, para no repetir casi la misma imagen.
- Primero plantas cultivadas (en maceta o jardín, como las de la app) y después
  observaciones silvestres verificadas ("research grade").
- Archivos nombrados inat_<id>.jpg: así se distinguen de tus fotos y se pueden borrar fácil.
- Respeta el límite de la API de iNaturalist (~1 petición por segundo).
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image

RAIZ = Path(__file__).resolve().parent.parent
IMAGENES = RAIZ / "Imagenes"
CREDITOS = IMAGENES / "CREDITOS_INATURALIST.csv"
# Fotos revisadas a mano y rechazadas (otra variedad, paisajes, frutos en la mano...).
# Una por línea: inat_<id>.jpg. El script nunca las vuelve a bajar.
DESCARTADAS = IMAGENES / "DESCARTADAS_INATURALIST.txt"
API = "https://api.inaturalist.org/v1/observations"
CABECERAS = {"User-Agent": "GardenTogether/1.0 (proyecto escolar de identificacion de plantas)"}
LICENCIAS = "cc0,cc-by,cc-by-sa"
EXT = {".jpg", ".jpeg", ".png", ".webp"}

# Nombre para buscar en iNaturalist cuando el científico del catálogo es una variedad
# comercial (que iNaturalist no registra) o un nombre general.
TAXON_MANUAL = {
    "Aglaonema_rojo": "Aglaonema",
    "Calatea": "Goeppertia",
    "Esparrago_cola_de_zorro": "Asparagus densiflorus",
    "Farolito_chino": "Callianthe picta",     # iNaturalist usa el nombre aceptado actual
    "Tecomaria": "Tecomaria capensis",
    "Filodendro_Birkin": None,   # cultivar sin taxón propio: tomar fotos propias
}


def taxon_de(clase: str, plantas: dict[str, dict]) -> str | None:
    if clase in TAXON_MANUAL:
        return TAXON_MANUAL[clase]
    p = plantas.get(clase.lower())
    if not p:
        return None
    nombre = re.sub(r"\(.*?\)|'.*?'|\bspp\.?|×", " ", p["nombre_cientifico"])
    return " ".join(nombre.split()) or None


def pedir_json(params: dict) -> dict:
    url = API + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(urllib.request.Request(url, headers=CABECERAS), timeout=30) as r:
        return json.load(r)


def candidatas(taxon: str, cuantas: int):
    """Genera (foto, observación) con licencia libre, una por observación."""
    vistas = set()
    for extra in ({"captive": "true"}, {"quality_grade": "research", "captive": "false"}):
        for pagina in range(1, 4):
            datos = pedir_json({"taxon_name": taxon, "photo_license": LICENCIAS, "photos": "true",
                                "per_page": 50, "page": pagina, "order_by": "votes", **extra})
            time.sleep(1)
            for obs in datos.get("results", []):
                if obs["id"] in vistas or not obs.get("taxon"):
                    continue
                # el taxón observado debe ser el buscado o uno de sus descendientes
                nombre_obs = obs["taxon"]["name"].lower()
                if not nombre_obs.startswith(taxon.lower()):
                    continue
                foto = next((f for f in obs.get("photos", [])
                             if (f.get("license_code") or "").lower() in LICENCIAS.split(",")), None)
                if foto:
                    vistas.add(obs["id"])
                    yield foto, obs
            if len(datos.get("results", [])) < 50:
                break


def descargar(foto: dict) -> Image.Image | None:
    url = foto["url"].replace("square", "large")   # ~1024 px de lado mayor
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=CABECERAS), timeout=30) as r:
            img = Image.open(io.BytesIO(r.read()))
            img.load()
        if min(img.size) < 400:
            return None
        return img.convert("RGB")
    except Exception:
        return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--meta", type=int, default=10, help="fotos totales que debe tener cada clase")
    ap.add_argument("--menos-de", type=int, default=5, help="solo completar clases con menos fotos que esto")
    ap.add_argument("--clases", nargs="*", help="limitar a estas carpetas")
    ap.add_argument("--solo-ver", action="store_true")
    args = ap.parse_args()

    plantas = {p["id"]: p for p in json.loads((RAIZ / "data" / "plantas.json").read_text(encoding="utf-8"))}
    conteo = {d.name: sum(1 for f in d.iterdir() if f.suffix.lower() in EXT)
              for d in sorted(IMAGENES.iterdir()) if d.is_dir() and d.name != "No_planta"}
    objetivo = [c for c, n in conteo.items() if n < args.menos_de and (not args.clases or c in args.clases)]
    descartadas = set(DESCARTADAS.read_text(encoding="utf-8").split()) if DESCARTADAS.exists() else set()

    nuevo = not CREDITOS.exists()
    with CREDITOS.open("a", newline="", encoding="utf-8") as fcsv:
        escritor = csv.writer(fcsv)
        if nuevo:
            escritor.writerow(["clase", "archivo", "taxon", "licencia", "autor", "observacion"])
        total = 0
        for clase in objetivo:
            faltan = args.meta - conteo[clase]
            taxon = taxon_de(clase, plantas)
            if not taxon:
                print(f"{clase}: sin nombre científico utilizable en iNaturalist; omitida")
                continue
            print(f"{clase} ({taxon}): tiene {conteo[clase]}, faltan {faltan}", flush=True)
            if args.solo_ver:
                continue
            hechas = 0
            try:
                for foto, obs in candidatas(taxon, faltan):
                    destino = IMAGENES / clase / f"inat_{foto['id']}.jpg"
                    if destino.exists() or destino.name in descartadas:
                        continue
                    img = descargar(foto)
                    time.sleep(0.5)
                    if img is None:
                        continue
                    img.save(destino, "JPEG", quality=90)
                    escritor.writerow([clase, destino.name, obs["taxon"]["name"], foto["license_code"],
                                       foto.get("attribution", ""), f"https://www.inaturalist.org/observations/{obs['id']}"])
                    hechas += 1
                    if hechas >= faltan:
                        break
            except Exception as e:
                print(f"  error con {clase}: {e}")
            total += hechas
            aviso = "" if hechas >= faltan else "  <- iNaturalist no tiene suficientes; toma fotos propias"
            print(f"  descargadas {hechas}{aviso}", flush=True)
    if not args.solo_ver:
        print(f"\nTotal descargadas: {total}. Créditos en {CREDITOS.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
