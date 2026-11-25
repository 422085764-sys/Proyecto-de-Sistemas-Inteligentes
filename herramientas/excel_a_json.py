"""
Convierte el catálogo de Excel (data/Datos plantas.xlsx) en data/plantas.json, el archivo que usa la app.

Así el Excel es la fuente: se editan los cuidados ahí y este script actualiza el JSON.

Uso (desde la carpeta del proyecto):
    python herramientas/excel_a_json.py --solo-ver     # muestra qué cambiaría, sin escribir nada
    python herramientas/excel_a_json.py                # escribe data/plantas.json
Después, si usas Supabase: python herramientas/subir_plantas_supabase.py

Columnas que lee de la hoja "Hoja1" (el orden no importa; acentos y mayúsculas tampoco):
    Id, Nombre de la planta, nombre_cientifico, descripción, Luz, agua, riego_dias, temperatura,
    humedad, maceta, Suelo, advertencias, ubicación, Zona, toxicidad, dificultad, imagen_url (opcional)
- advertencias: varias en la misma celda, separadas por "; " y cada una empezando con mayúscula
  (un ";" seguido de minúscula se considera parte de la misma advertencia).
- Zona: solo sol, indirecta o sombra (lo exige supabase/esquema.sql).

El Excel no tiene clase_modelo (el nombre de la clase del modelo). El script la conserva de
data/plantas.json para cada id; si una planta no la tiene, se la asigna cuando su id coincide con
una clase de modelo/clases.json (por ejemplo arbol_paraguas -> Arbol_paraguas); si no, queda vacía (null).
Si hay errores (id repetido, zona inválida, riego no numérico...) no escribe nada.
"""
from __future__ import annotations

import argparse
import json
import re
import unicodedata
from pathlib import Path

import openpyxl

RAIZ = Path(__file__).resolve().parent.parent
EXCEL = RAIZ / "data" / "Datos plantas.xlsx"
SALIDA = RAIZ / "data" / "plantas.json"
CLASES = RAIZ / "modelo" / "clases.json"
HOJA = "Hoja1"
ZONAS = {"sol", "indirecta", "sombra"}

# encabezado del Excel (normalizado) -> campo del JSON
COLUMNAS = {
    "id": "id", "nombre_de_la_planta": "nombre_comun", "nombre_cientifico": "nombre_cientifico",
    "descripcion": "descripcion", "luz": "luz", "agua": "agua", "riego_dias": "riego_dias",
    "temperatura": "temperatura", "humedad": "humedad", "maceta": "maceta", "suelo": "suelo",
    "advertencias": "advertencias", "ubicacion": "ubicacion", "zona": "zona",
    "toxicidad": "toxicidad", "dificultad": "dificultad", "imagen_url": "imagen_url",
}
ORDEN = ["id", "clase_modelo", "nombre_comun", "nombre_cientifico", "descripcion", "luz", "agua",
         "riego_dias", "temperatura", "humedad", "maceta", "suelo", "advertencias", "ubicacion",
         "zona", "toxicidad", "dificultad", "imagen_url"]
OBLIGATORIOS = ["id", "nombre_comun", "nombre_cientifico", "riego_dias", "zona"]


def normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", texto.lower()).strip("_")


def leer_excel() -> tuple[list[dict], list[str]]:
    ws = openpyxl.load_workbook(EXCEL, data_only=True)[HOJA]   # data_only: valores, no fórmulas
    filas = list(ws.iter_rows(values_only=True))
    encabezados = [COLUMNAS.get(normalizar(h)) if h else None for h in filas[0]]
    faltan = [c for c in COLUMNAS.values() if c != "imagen_url" and c not in encabezados]
    if faltan:
        return [], [f"faltan columnas en el Excel: {faltan}"]

    plantas, errores = [], []
    for n, fila in enumerate(filas[1:], start=2):
        if not any(v not in (None, "") for v in fila):
            continue                                            # fila vacía
        p = {}
        for campo, valor in zip(encabezados, fila):
            if campo:
                p[campo] = valor.strip() if isinstance(valor, str) else valor
        p["id"] = normalizar(p.get("id") or "")
        for campo in OBLIGATORIOS:
            if p.get(campo) in (None, ""):
                errores.append(f"fila {n}: falta {campo}")
        try:
            p["riego_dias"] = int(p.get("riego_dias"))
        except (TypeError, ValueError):
            errores.append(f"fila {n}: riego_dias debe ser un número ({p.get('riego_dias')!r})")
        p["zona"] = (p.get("zona") or "").strip().lower()
        if p["zona"] not in ZONAS:
            errores.append(f"fila {n}: zona '{p['zona']}' no es sol, indirecta ni sombra")
        # "; " seguido de mayúscula = nueva advertencia (un ";" dentro de una advertencia va seguido de minúscula)
        texto = str(p.get("advertencias") or "")
        p["advertencias"] = [a.strip() for a in re.split(r";\s+(?=[A-ZÁÉÍÓÚÑ¿¡])", texto) if a.strip()]
        if not p.get("imagen_url"):
            p.pop("imagen_url", None)
        plantas.append(p)

    ids = [p["id"] for p in plantas]
    errores += [f"id repetido: {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
    return plantas, errores


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--solo-ver", action="store_true", help="muestra los cambios sin escribir")
    args = ap.parse_args()

    plantas, errores = leer_excel()
    if errores:
        print("No se escribió nada. Corrige el Excel:")
        for e in errores:
            print("  -", e)
        raise SystemExit(1)

    anteriores = {p["id"]: p for p in json.loads(SALIDA.read_text(encoding="utf-8"))} if SALIDA.exists() else {}
    clases = json.loads(CLASES.read_text(encoding="utf-8")) if CLASES.exists() else []
    clase_por_id = {normalizar(c): c for c in clases if c != "No_planta"}
    for p in plantas:
        # la que ya tenía; si no tenía, la del modelo cuando el id coincide con una clase entrenada
        p["clase_modelo"] = anteriores.get(p["id"], {}).get("clase_modelo") or clase_por_id.get(p["id"])
    plantas = sorted(({k: p[k] for k in ORDEN if k in p} for p in plantas), key=lambda p: p["id"])

    nuevas = [p["id"] for p in plantas if p["id"] not in anteriores]
    quitadas = sorted(set(anteriores) - {p["id"] for p in plantas})
    cambiadas = {p["id"]: [k for k in ORDEN if p.get(k) != anteriores[p["id"]].get(k)]
                 for p in plantas if p["id"] in anteriores and p != anteriores[p["id"]]}
    print(f"Excel: {len(plantas)} plantas | nuevas: {len(nuevas)} | cambiadas: {len(cambiadas)} | "
          f"quitadas: {len(quitadas)}")
    for i in nuevas:
        print(f"  + {i}")
    for i, campos in cambiadas.items():
        print(f"  ~ {i}: {', '.join(campos)}")
    for i in quitadas:
        print(f"  - {i}")
    sin_clase = [p["id"] for p in plantas if not p["clase_modelo"]]
    print(f"Sin clase_modelo (el modelo no las reconoce): {len(sin_clase)}")

    if args.solo_ver:
        print("\n(solo ver: no se escribió nada)")
        return
    lineas = ",\n".join("  " + json.dumps(p, ensure_ascii=False) for p in plantas)
    SALIDA.write_text("[\n" + lineas + "\n]\n", encoding="utf-8")
    print(f"\nEscrito: {SALIDA.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
