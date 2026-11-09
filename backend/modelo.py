"""
Carga del modelo de clasificación y predicción.

Si todavía no existe el archivo del modelo (modelo/plantas.keras) o TensorFlow
no está instalado, el backend funciona en "modo demo": devuelve predicciones
aleatorias para que puedas probar la interfaz completa mientras entrenas.
"""
from __future__ import annotations

import io
import json
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

RAIZ = Path(__file__).resolve().parent.parent
RUTA_MODELO = RAIZ / "modelo" / "plantas.keras"
RUTA_CLASES = RAIZ / "modelo" / "clases.json"
TAMANO_ENTRADA = (224, 224)  # debe coincidir con el usado en el entrenamiento


class Clasificador:
    def __init__(self) -> None:
        self.modelo = None
        self.clases: list[str] = []
        self.modo = "demo"
        self._cargar()

    def _cargar(self) -> None:
        if not (RUTA_MODELO.exists() and RUTA_CLASES.exists()):
            print("[modelo] No se encontró modelo/plantas.keras: arrancando en modo demo")
            return
        try:
            import tensorflow as tf  # import diferido: TF tarda en cargar
        except ImportError:
            print("[modelo] TensorFlow no está instalado: arrancando en modo demo")
            return
        self.modelo = tf.keras.models.load_model(RUTA_MODELO)
        self.clases = json.loads(RUTA_CLASES.read_text(encoding="utf-8"))
        self.modo = "modelo"
        print(f"[modelo] Modelo cargado con {len(self.clases)} clases")

    @staticmethod
    def preparar_imagen(datos: bytes) -> np.ndarray:
        img = Image.open(io.BytesIO(datos))
        img = ImageOps.exif_transpose(img).convert("RGB")  # corrige fotos giradas del celular
        img = ImageOps.fit(img, TAMANO_ENTRADA)            # recorte centrado, sin deformar
        arr = np.asarray(img, dtype=np.float32)            # EfficientNet espera valores 0-255
        return np.expand_dims(arr, 0)

    def predecir(self, datos: bytes, clases_demo: list[str], top_k: int = 3) -> list[dict]:
        """Regresa [{'clase': str, 'confianza': float}, ...] ordenado de mayor a menor."""
        if self.modo == "demo":
            elegidas = random.sample(clases_demo, k=min(top_k, len(clases_demo)))
            confs = sorted([random.uniform(0.55, 0.97)] + [random.uniform(0.01, 0.2) for _ in elegidas[1:]], reverse=True)
            return [{"clase": c, "confianza": round(p, 4)} for c, p in zip(elegidas, confs)]

        x = self.preparar_imagen(datos)
        probs = self.modelo.predict(x, verbose=0)[0]
        indices = np.argsort(probs)[::-1][:top_k]
        return [{"clase": self.clases[i], "confianza": round(float(probs[i]), 4)} for i in indices]
