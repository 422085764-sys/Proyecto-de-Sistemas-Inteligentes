"""
API de Garden Together.

Ejecutar desde la carpeta del proyecto:
    uvicorn backend.main:app --reload
y abrir http://localhost:8000
"""
from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

from fastapi import FastAPI, File, Form, HTTPException, UploadFile  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from .base_datos import crear_base, normalizar  # noqa: E402
from .modelo import CLASE_NO_PLANTA, Clasificador  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
TAMANO_MAX = 8 * 1024 * 1024  # 8 MB por foto

app = FastAPI(title="Garden Together API", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

base = crear_base()
clasificador = Clasificador()


def buscar_planta(clase: str) -> dict | None:
    """Relaciona el nombre de clase del modelo (nombre de carpeta) con una planta del catálogo."""
    clase_n = normalizar(clase)
    for p in base.plantas():
        if p.get("clase_modelo") == clase or p["id"] == clase_n:
            return p
    for p in base.plantas():  # coincidencia flexible: "Monstera Deliciosa (Monstera deliciosa)"
        if p["id"] in clase_n or normalizar(p["nombre_cientifico"]) in clase_n:
            return p
    return None


@app.get("/api/estado")
def estado():
    return {"modo_modelo": clasificador.modo, "motor": clasificador.motor, "base_datos": base.nombre,
            "clases": len(clasificador.clases), "plantas": len(base.plantas())}


@app.post("/api/identificar")
async def identificar(imagen: UploadFile = File(...), guardar: bool = Form(True)):
    if not (imagen.content_type or "").startswith("image/"):
        raise HTTPException(400, "El archivo no es una imagen")
    datos = await imagen.read()
    if len(datos) > TAMANO_MAX:
        raise HTTPException(413, "La imagen pesa más de 8 MB")

    clases_demo = [p.get("clase_modelo") or p["id"] for p in base.plantas()]
    try:
        # top 4: si "No_planta" aparece entre ellas, igual quedan 3 opciones de plantas
        predicciones = clasificador.predecir(datos, clases_demo, top_k=4)
    except Exception as e:  # imagen corrupta o formato raro
        raise HTTPException(400, f"No se pudo procesar la imagen: {e}")

    if predicciones[0]["clase"] == CLASE_NO_PLANTA:
        # No se guarda la foto: puede ser una persona u otra cosa privada
        return {"modo": clasificador.modo, "es_planta": False, "escaneo_id": None,
                "confianza_no_planta": predicciones[0]["confianza"], "resultados": []}

    resultados = []
    for pred in predicciones:
        if pred["clase"] == CLASE_NO_PLANTA:
            continue
        planta = buscar_planta(pred["clase"])
        resultados.append({**pred, "planta": planta})
    resultados = resultados[:3]

    principal = resultados[0]
    escaneo = None
    if guardar:
        try:
            escaneo = base.guardar_escaneo(datos, (principal["planta"] or {}).get("id"), principal["confianza"])
        except Exception as e:  # que una falla al guardar no rompa la identificación
            print(f"[datos] No se pudo guardar el escaneo: {e}")

    return {"modo": clasificador.modo, "es_planta": True, "escaneo_id": escaneo["id"] if escaneo else None,
            "resultados": resultados}


class Retro(BaseModel):
    correcta: bool
    planta_real: str | None = None


@app.post("/api/escaneos/{escaneo_id}/retro")
def retroalimentar(escaneo_id: str, retro: Retro):
    base.retroalimentar(escaneo_id, retro.correcta, retro.planta_real)
    return {"ok": True}


@app.get("/api/plantas")
def plantas():
    return base.plantas()


@app.get("/api/plantas/{planta_id}")
def planta(planta_id: str):
    p = base.planta(planta_id)
    if not p:
        raise HTTPException(404, "Planta no encontrada")
    return p


class NuevaEnJardin(BaseModel):
    planta_id: str
    apodo: str | None = None


@app.get("/api/jardin")
def jardin():
    return base.jardin()


@app.post("/api/jardin")
def agregar(item: NuevaEnJardin):
    if not base.planta(item.planta_id):
        raise HTTPException(404, "Planta no encontrada")
    return base.agregar_jardin(item.planta_id, item.apodo)


@app.post("/api/jardin/{item_id}/regar")
def regar(item_id: str):
    base.regar(item_id)
    return {"ok": True}


@app.delete("/api/jardin/{item_id}")
def quitar(item_id: str):
    base.quitar_jardin(item_id)
    return {"ok": True}


# Archivos estáticos: fotos locales y la interfaz web (siempre al final)
app.mount("/data/escaneos", StaticFiles(directory=RAIZ / "data" / "escaneos", check_dir=False), name="fotos")
app.mount("/", StaticFiles(directory=RAIZ / "frontend", html=True), name="frontend")
