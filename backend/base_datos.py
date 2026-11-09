"""
Acceso a datos.

Con SUPABASE_URL y SUPABASE_KEY en el archivo .env usa Supabase (Postgres +
Storage para las fotos). Sin esas variables usa archivos JSON locales en
data/, útil para desarrollar sin internet.
"""
from __future__ import annotations

import io
import json
import os
import re
import unicodedata
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from PIL import Image, ImageOps

RAIZ = Path(__file__).resolve().parent.parent
DATA = RAIZ / "data"
BUCKET = os.getenv("SUPABASE_BUCKET", "escaneos")


def normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", texto.lower()).strip("_")


def comprimir(datos: bytes, lado_max: int = 800) -> bytes:
    """Reduce la foto antes de subirla para no gastar el 1 GB gratuito."""
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(datos))).convert("RGB")
    img.thumbnail((lado_max, lado_max))
    salida = io.BytesIO()
    img.save(salida, "JPEG", quality=82)
    return salida.getvalue()


class BaseLocal:
    nombre = "local"

    def __init__(self) -> None:
        self._plantas = json.loads((DATA / "plantas.json").read_text(encoding="utf-8"))
        self._jardin_ruta = DATA / "jardin.json"
        self._escaneos_ruta = DATA / "escaneos.json"
        (DATA / "escaneos").mkdir(exist_ok=True)

    def _leer(self, ruta: Path) -> list:
        return json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else []

    def _escribir(self, ruta: Path, datos: list) -> None:
        ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")

    def plantas(self) -> list[dict]:
        return self._plantas

    def planta(self, planta_id: str) -> dict | None:
        return next((p for p in self._plantas if p["id"] == planta_id), None)

    def guardar_escaneo(self, imagen: bytes | None, planta_id: str | None, confianza: float) -> dict:
        registro = {"id": str(uuid.uuid4()), "planta_id": planta_id, "confianza": confianza,
                    "imagen_url": None, "correcta": None,
                    "creado": datetime.now(timezone.utc).isoformat()}
        if imagen:
            nombre = f"{registro['id']}.jpg"
            (DATA / "escaneos" / nombre).write_bytes(comprimir(imagen))
            registro["imagen_url"] = f"/data/escaneos/{nombre}"
        escaneos = self._leer(self._escaneos_ruta)
        escaneos.append(registro)
        self._escribir(self._escaneos_ruta, escaneos)
        return registro

    def retroalimentar(self, escaneo_id: str, correcta: bool, planta_real: str | None) -> None:
        escaneos = self._leer(self._escaneos_ruta)
        for e in escaneos:
            if e["id"] == escaneo_id:
                e["correcta"], e["planta_real"] = correcta, planta_real
        self._escribir(self._escaneos_ruta, escaneos)

    def jardin(self) -> list[dict]:
        return self._leer(self._jardin_ruta)

    def agregar_jardin(self, planta_id: str, apodo: str | None) -> dict:
        jardin = self._leer(self._jardin_ruta)
        item = {"id": str(uuid.uuid4()), "planta_id": planta_id, "apodo": apodo,
                "ultimo_riego": date.today().isoformat(),
                "agregada": datetime.now(timezone.utc).isoformat()}
        jardin.append(item)
        self._escribir(self._jardin_ruta, jardin)
        return item

    def regar(self, item_id: str) -> None:
        jardin = self._leer(self._jardin_ruta)
        for j in jardin:
            if j["id"] == item_id:
                j["ultimo_riego"] = date.today().isoformat()
        self._escribir(self._jardin_ruta, jardin)

    def quitar_jardin(self, item_id: str) -> None:
        self._escribir(self._jardin_ruta, [j for j in self._leer(self._jardin_ruta) if j["id"] != item_id])


class BaseSupabase:
    nombre = "supabase"

    def __init__(self, url: str, key: str) -> None:
        from supabase import create_client
        self.db = create_client(url, key)
        self._cache: list[dict] | None = None

    def plantas(self) -> list[dict]:
        if self._cache is None:  # el catálogo casi no cambia; se guarda en memoria
            self._cache = self.db.table("plantas").select("*").order("nombre_comun").execute().data
        return self._cache

    def planta(self, planta_id: str) -> dict | None:
        return next((p for p in self.plantas() if p["id"] == planta_id), None)

    def guardar_escaneo(self, imagen: bytes | None, planta_id: str | None, confianza: float) -> dict:
        escaneo_id = str(uuid.uuid4())
        url = None
        if imagen:
            ruta = f"{date.today():%Y-%m}/{escaneo_id}.jpg"
            self.db.storage.from_(BUCKET).upload(ruta, comprimir(imagen), {"content-type": "image/jpeg"})
            url = self.db.storage.from_(BUCKET).get_public_url(ruta)
        fila = {"id": escaneo_id, "planta_id": planta_id, "confianza": confianza, "imagen_url": url}
        return self.db.table("escaneos").insert(fila).execute().data[0]

    def retroalimentar(self, escaneo_id: str, correcta: bool, planta_real: str | None) -> None:
        self.db.table("escaneos").update({"correcta": correcta, "planta_real": planta_real}).eq("id", escaneo_id).execute()

    def jardin(self) -> list[dict]:
        return self.db.table("jardin").select("*").order("agregada").execute().data

    def agregar_jardin(self, planta_id: str, apodo: str | None) -> dict:
        fila = {"planta_id": planta_id, "apodo": apodo, "ultimo_riego": date.today().isoformat()}
        return self.db.table("jardin").insert(fila).execute().data[0]

    def regar(self, item_id: str) -> None:
        self.db.table("jardin").update({"ultimo_riego": date.today().isoformat()}).eq("id", item_id).execute()

    def quitar_jardin(self, item_id: str) -> None:
        self.db.table("jardin").delete().eq("id", item_id).execute()


def crear_base():
    url, key = os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY")
    if url and key:
        print("[datos] Usando Supabase")
        return BaseSupabase(url, key)
    print("[datos] Sin credenciales de Supabase: usando archivos JSON en data/")
    return BaseLocal()
