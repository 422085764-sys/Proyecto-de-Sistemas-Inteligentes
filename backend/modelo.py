"""
Carga del modelo de clasificación y predicción.

Busca el modelo en este orden:
1. modelo/plantas.keras con TensorFlow (uso local, después de entrenar).
2. modelo/plantas.tflite con LiteRT (`ai-edge-litert`) o, si no está, con tf.lite.
   Es la opción para servidores con poca RAM como Render: pesa ~5 MB y no
   necesita TensorFlow completo.
3. Si no hay modelo ni librería para leerlo, arranca en "modo demo": devuelve
   predicciones aleatorias para poder probar la interfaz.

La variable de entorno MODELO_MOTOR=tflite fuerza la opción 2 (sirve para
probar en local lo mismo que correrá en Render).
"""
from __future__ import annotations

import io
import json
import os
import random
import threading
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

RAIZ = Path(__file__).resolve().parent.parent
RUTA_MODELO = RAIZ / "modelo" / "plantas.keras"
RUTA_TFLITE = RAIZ / "modelo" / "plantas.tflite"
RUTA_CLASES = RAIZ / "modelo" / "clases.json"
TAMANO_ENTRADA = (224, 224)  # debe coincidir con el usado en el entrenamiento
# Carpeta de Imagenes/ con fotos que NO son plantas (personas, objetos, mascotas...).
# Si el modelo la elige como primera opción, la API responde "no es una planta".
CLASE_NO_PLANTA = "No_planta"


def _interprete_tflite():
    """Regresa la clase Interpreter disponible, o None."""
    try:
        from ai_edge_litert.interpreter import Interpreter  # paquete ligero (Linux/macOS)
        return Interpreter
    except ImportError:
        pass
    try:
        import tensorflow as tf
        return tf.lite.Interpreter
    except (ImportError, AttributeError):
        return None


class Clasificador:
    def __init__(self) -> None:
        self.modelo = None
        self.interprete = None
        self.clases: list[str] = []
        self.modo = "demo"
        self.motor = None          # "keras" o "tflite"
        self._candado = threading.Lock()   # el intérprete TFLite no es seguro entre hilos
        self._cargar()

    def _cargar(self) -> None:
        if not RUTA_CLASES.exists():
            print("[modelo] No se encontró modelo/clases.json: arrancando en modo demo")
            return
        self.clases = json.loads(RUTA_CLASES.read_text(encoding="utf-8"))
        forzar_tflite = os.getenv("MODELO_MOTOR", "").lower() == "tflite"

        if RUTA_MODELO.exists() and not forzar_tflite:
            try:
                import tensorflow as tf  # import diferido: TF tarda en cargar
                self.modelo = tf.keras.models.load_model(RUTA_MODELO)
                self.modo, self.motor = "modelo", "keras"
                print(f"[modelo] plantas.keras cargado con {len(self.clases)} clases")
                return
            except ImportError:
                print("[modelo] TensorFlow no está instalado; se intenta con plantas.tflite")

        if RUTA_TFLITE.exists():
            Interpreter = _interprete_tflite()
            if Interpreter is None:
                print("[modelo] Falta ai-edge-litert o tensorflow para leer plantas.tflite: modo demo")
                return
            self.interprete = Interpreter(model_path=str(RUTA_TFLITE))
            self.interprete.allocate_tensors()
            self._entrada = self.interprete.get_input_details()[0]["index"]
            self._salida = self.interprete.get_output_details()[0]["index"]
            self.modo, self.motor = "modelo", "tflite"
            print(f"[modelo] plantas.tflite cargado con {len(self.clases)} clases")
            return

        print("[modelo] No se encontró plantas.keras ni plantas.tflite: arrancando en modo demo")

    @staticmethod
    def preparar_imagen(datos: bytes) -> np.ndarray:
        img = Image.open(io.BytesIO(datos))
        img = ImageOps.exif_transpose(img).convert("RGB")  # corrige fotos giradas del celular
        img = ImageOps.fit(img, TAMANO_ENTRADA)            # recorte centrado, sin deformar
        arr = np.asarray(img, dtype=np.float32)            # EfficientNet espera valores 0-255
        return np.expand_dims(arr, 0)

    def _probabilidades(self, x: np.ndarray) -> np.ndarray:
        if self.motor == "tflite":
            with self._candado:
                self.interprete.set_tensor(self._entrada, x)
                self.interprete.invoke()
                return self.interprete.get_tensor(self._salida)[0].copy()
        return self.modelo.predict(x, verbose=0)[0]

    def predecir(self, datos: bytes, clases_demo: list[str], top_k: int = 3) -> list[dict]:
        """Regresa [{'clase': str, 'confianza': float}, ...] ordenado de mayor a menor."""
        if self.modo == "demo":
            elegidas = random.sample(clases_demo, k=min(top_k, len(clases_demo)))
            confs = sorted([random.uniform(0.55, 0.97)] + [random.uniform(0.01, 0.2) for _ in elegidas[1:]], reverse=True)
            return [{"clase": c, "confianza": round(p, 4)} for c, p in zip(elegidas, confs)]

        probs = self._probabilidades(self.preparar_imagen(datos))
        indices = np.argsort(probs)[::-1][:top_k]
        return [{"clase": self.clases[i], "confianza": round(float(probs[i]), 4)} for i in indices]
