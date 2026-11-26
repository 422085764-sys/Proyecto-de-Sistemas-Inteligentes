# %% [markdown]
# # Garden Together · Entrenamiento con nuestras propias fotos
#
# **Dónde correrlo**
# - **Local (forma principal, Python 3.12 + tensorflow en CPU):** desde la carpeta del proyecto,
#   con el venv activo: `python entrenamiento/entrenar_modelo.py`.
#   Usa `Imagenes/`, trabaja en `dataset/` y deja el resultado en `modelo/`.
# - **Google Colab (alternativa con GPU):** sube `entrenamiento/entrenar_modelo.ipynb`
#   (Archivo > Subir cuaderno), activa GPU T4 y sube antes `Imagenes.zip` a `Mi unidad/GardenTogether/`.
#
# **Qué hace**
# 1. Toma las carpetas de `Imagenes/` (una por planta). El nombre de la carpeta ES la clase,
#    y debe ser igual al campo `clase_modelo` de `data/plantas.json`.
# 2. Descarta clases con menos de `MINIMO_FOTOS` fotos y divide cada clase en
#    entrenamiento / validación / prueba (70/15/15, mínimo 1 foto en val y en test).
# 3. Transfer learning con EfficientNetB0 (preentrenada con ImageNet): primero se entrena
#    solo la cabeza nueva y luego se ajustan las últimas capas.
# 4. Evalúa con el conjunto de prueba y guarda `plantas.keras`, `clases.json`,
#    `plantas.tflite` (para Render), gráficas y `reporte.json`.

# %% 1. Configuración y ubicación de las imágenes
import json
import math
import random
import shutil
import sys
import zipfile
from pathlib import Path

EN_COLAB = "google.colab" in sys.modules

MINIMO_FOTOS = 5          # clases con menos fotos no se entrenan (ver revisar_imagenes.py)
PROP_VAL = 0.15
PROP_TEST = 0.15
TAM = (224, 224)          # debe coincidir con TAMANO_ENTRADA de backend/modelo.py
LADO_GUARDADO = 320       # se reducen las fotos (de ~1500 px) para que el entrenamiento sea rápido
LOTE = 16
SEMILLA = 42

if EN_COLAB:
    from google.colab import drive
    drive.mount("/content/drive")
    CARPETA_DRIVE = Path("/content/drive/MyDrive/GardenTogether")
    TRABAJO = Path("/content")
    ORIGEN = TRABAJO / "Imagenes"
    if not ORIGEN.exists():
        # Se extrae a mano para aceptar zips hechos en Windows (rutas con "\").
        with zipfile.ZipFile(CARPETA_DRIVE / "Imagenes.zip") as z:
            for info in z.infolist():
                nombre = info.filename.replace("\\", "/")
                if nombre.endswith("/"):
                    continue
                destino = TRABAJO / nombre
                destino.parent.mkdir(parents=True, exist_ok=True)
                destino.write_bytes(z.read(info))
    SALIDA = TRABAJO / "salida"
else:
    RAIZ = Path.cwd()     # ejecutar desde la carpeta del proyecto
    TRABAJO = RAIZ
    ORIGEN = RAIZ / "Imagenes antes de procesar"
    SALIDA = RAIZ / "modelo"

DESTINO = TRABAJO / "dataset"   # copia dividida en train/val/test (está en .gitignore)
SALIDA.mkdir(parents=True, exist_ok=True)
assert ORIGEN.exists(), f"No encuentro la carpeta de imágenes: {ORIGEN}"
print("Imágenes en:", ORIGEN)

if not EN_COLAB:
    import matplotlib
    matplotlib.use("Agg")   # en local solo se guardan las gráficas como PNG, sin abrir ventanas


def mostrar():
    """En Colab muestra la gráfica; en local solo la guarda (no bloquea el script)."""
    import matplotlib.pyplot as plt
    if EN_COLAB:
        plt.show()
    else:
        plt.close()


# %% 2. Selección de clases y división estratificada train / val / test
from PIL import Image, ImageOps

random.seed(SEMILLA)
EXT = {".jpg", ".jpeg", ".png", ".webp"}


def fotos_validas(carpeta: Path) -> list[Path]:
    validas = []
    for f in sorted(carpeta.iterdir()):
        if f.suffix.lower() not in EXT:
            continue
        try:
            with Image.open(f) as im:
                im.verify()          # descarta archivos corruptos
            validas.append(f)
        except Exception:
            print("  corrupta, se omite:", f.name)
    return validas


por_clase = {d.name: fotos_validas(d) for d in sorted(ORIGEN.iterdir()) if d.is_dir()}
clases = sorted(c for c, fs in por_clase.items() if len(fs) >= MINIMO_FOTOS)
excluidas = sorted(c for c, fs in por_clase.items() if len(fs) < MINIMO_FOTOS)
print(f"Clases a entrenar: {len(clases)}  |  excluidas (< {MINIMO_FOTOS} fotos): {len(excluidas)}")

shutil.rmtree(DESTINO, ignore_errors=True)
division = {}
for clase in clases:
    fotos = por_clase[clase][:]
    random.shuffle(fotos)
    n = len(fotos)
    n_test = max(1, round(n * PROP_TEST))
    n_val = max(1, round(n * PROP_VAL))
    partes = {"test": fotos[:n_test], "val": fotos[n_test:n_test + n_val], "train": fotos[n_test + n_val:]}
    division[clase] = {p: len(fs) for p, fs in partes.items()}
    for parte, archivos in partes.items():
        carpeta = DESTINO / parte / clase
        carpeta.mkdir(parents=True, exist_ok=True)
        for f in archivos:
            # exif_transpose: endereza fotos de celular igual que lo hace el backend
            img = ImageOps.exif_transpose(Image.open(f)).convert("RGB")
            escala = LADO_GUARDADO / min(img.size)
            if escala < 1:
                img = img.resize((round(img.width * escala), round(img.height * escala)), Image.LANCZOS)
            img.save(carpeta / (f.stem + ".jpg"), "JPEG", quality=92)

totales = {p: sum(d[p] for d in division.values()) for p in ("train", "val", "test")}
print("Fotos por parte:", totales)
(SALIDA / "division.json").write_text(json.dumps(division, ensure_ascii=False, indent=2), encoding="utf-8")

# %% 3. Cargar los datos y aumento de datos
import numpy as np
import tensorflow as tf

print("TensorFlow", tf.__version__, "| GPU:", tf.config.list_physical_devices("GPU"))
tf.keras.utils.set_random_seed(SEMILLA)


def cargar(parte, mezclar):
    # class_names=clases fija el ORDEN de las clases: el índice i del modelo = clases[i]
    # crop_to_aspect_ratio=True recorta al centro, igual que ImageOps.fit en el backend
    return tf.keras.utils.image_dataset_from_directory(
        DESTINO / parte, image_size=TAM, batch_size=LOTE, shuffle=mezclar, seed=SEMILLA,
        class_names=clases, label_mode="int", crop_to_aspect_ratio=True)


aumento = tf.keras.Sequential([
    tf.keras.layers.RandomFlip("horizontal"),
    tf.keras.layers.RandomRotation(0.08),          # ±~30°
    tf.keras.layers.RandomZoom(0.2),
    tf.keras.layers.RandomTranslation(0.1, 0.1),
    tf.keras.layers.RandomBrightness(0.2),          # rango 0-255 por defecto
    tf.keras.layers.RandomContrast(0.2),
], name="aumento")

# El aumento se aplica al dataset, NO dentro del modelo: así plantas.keras queda limpio
# para cargarlo en el backend y convertirlo a TFLite sin capas aleatorias.
ds_train = cargar("train", True).map(lambda x, y: (aumento(x, training=True), y),
                                     num_parallel_calls=tf.data.AUTOTUNE).prefetch(tf.data.AUTOTUNE)
ds_val = cargar("val", False).cache().prefetch(tf.data.AUTOTUNE)
ds_test = cargar("test", False).cache()

# Pesos por clase: compensan que Geranio tenga 82 fotos y otras solo 5.
# Se usa la raíz cuadrada del peso "balanceado" para no exagerar con las clases mínimas.
conteo_train = np.array([division[c]["train"] for c in clases], dtype=float)
pesos = np.sqrt(conteo_train.sum() / (len(clases) * conteo_train))
pesos = pesos / pesos.mean()
pesos_clase = {i: float(w) for i, w in enumerate(pesos)}

# %% 4. Modelo: EfficientNetB0 + cabeza nueva
base = tf.keras.applications.EfficientNetB0(include_top=False, weights="imagenet", input_shape=TAM + (3,))
base.trainable = False                    # fase 1: base congelada

entradas = tf.keras.Input(shape=TAM + (3,), name="imagen")   # píxeles 0-255 (EfficientNet normaliza adentro)
x = base(entradas, training=False)
x = tf.keras.layers.GlobalAveragePooling2D()(x)
x = tf.keras.layers.Dropout(0.4)(x)
salidas = tf.keras.layers.Dense(len(clases), activation="softmax", name="clase")(x)
modelo = tf.keras.Model(entradas, salidas, name="garden_together")

METRICAS = ["accuracy", tf.keras.metrics.SparseTopKCategoricalAccuracy(k=3, name="top3")]


def callbacks(nombre):
    return [
        tf.keras.callbacks.EarlyStopping(monitor="val_loss", patience=6, restore_best_weights=True),
        tf.keras.callbacks.ReduceLROnPlateau(monitor="val_loss", factor=0.3, patience=3, min_lr=1e-7, verbose=1),
        tf.keras.callbacks.ModelCheckpoint(str(DESTINO / f"mejor_{nombre}.keras"), monitor="val_loss", save_best_only=True),
    ]


# %% 5. Fase 1: entrenar solo la cabeza nueva
modelo.compile(optimizer=tf.keras.optimizers.Adam(1e-3),
               loss="sparse_categorical_crossentropy", metrics=METRICAS)
hist1 = modelo.fit(ds_train, validation_data=ds_val, epochs=40,
                   class_weight=pesos_clase, callbacks=callbacks("fase1"))

# %% 6. Fase 2: ajuste fino de las últimas capas de EfficientNet
base.trainable = True
for capa in base.layers[:-30]:
    capa.trainable = False
for capa in base.layers:                  # BatchNorm congeladas: con pocas fotos se desajustan
    if isinstance(capa, tf.keras.layers.BatchNormalization):
        capa.trainable = False

modelo.compile(optimizer=tf.keras.optimizers.Adam(2e-5),
               loss="sparse_categorical_crossentropy", metrics=METRICAS)
hist2 = modelo.fit(ds_train, validation_data=ds_val, epochs=25,
                   class_weight=pesos_clase, callbacks=callbacks("fase2"))

# %% 7. Evaluación con el conjunto de prueba (cifras para el reporte)
import matplotlib.pyplot as plt
from sklearn.metrics import ConfusionMatrixDisplay, classification_report, confusion_matrix

y_real = np.concatenate([y.numpy() for _, y in ds_test])
probs = modelo.predict(ds_test, verbose=0)
y_pred = probs.argmax(axis=1)
conf_max = probs.max(axis=1)

exactitud = float((y_pred == y_real).mean())
top3 = float(np.mean([y in np.argsort(p)[-3:] for y, p in zip(y_real, probs)]))
print(f"\nExactitud en prueba: {exactitud:.1%}   |   Top-3: {top3:.1%}   ({len(y_real)} fotos)\n")
print(classification_report(y_real, y_pred, labels=range(len(clases)), target_names=clases,
                            digits=3, zero_division=0))

# Matriz de confusión
mc = confusion_matrix(y_real, y_pred, labels=range(len(clases)))
fig, ax = plt.subplots(figsize=(22, 22))
ConfusionMatrixDisplay(mc, display_labels=clases).plot(ax=ax, xticks_rotation=90, colorbar=False,
                                                       cmap="Greens", include_values=False)
plt.tight_layout(); plt.savefig(SALIDA / "matriz_confusion.png", dpi=120); mostrar()

# Pares que más se confunden (útil para decidir qué fotos tomar)
confusiones = [(mc[i, j], clases[i], clases[j]) for i in range(len(clases))
               for j in range(len(clases)) if i != j and mc[i, j] > 0]
print("Confusiones más frecuentes (real -> predicha):")
for n, real, pred in sorted(confusiones, reverse=True)[:10]:
    print(f"  {n}x  {real} -> {pred}")

# Curvas de entrenamiento
h = {k: hist1.history[k] + hist2.history[k] for k in ("accuracy", "val_accuracy", "loss", "val_loss")}
fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4))
for a, k, titulo in ((a1, "accuracy", "Exactitud"), (a2, "loss", "Pérdida")):
    a.plot(h[k], label="entrenamiento"); a.plot(h["val_" + k], label="validación")
    a.axvline(len(hist1.history["loss"]) - 0.5, ls="--", c="gray")   # inicio del ajuste fino
    a.set_title(titulo); a.set_xlabel("época"); a.legend()
plt.tight_layout(); plt.savefig(SALIDA / "curvas.png", dpi=120); mostrar()

# Umbral de confianza: qué pasa si solo damos respuesta directa arriba de cierto %
print("\nUmbral | % fotos con respuesta directa | exactitud de esas respuestas")
tabla_umbral = []
for t in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9):
    m = conf_max >= t
    cobertura = float(m.mean())
    acc = float((y_pred[m] == y_real[m]).mean()) if m.any() else float("nan")
    tabla_umbral.append({"umbral": t, "cobertura": cobertura, "exactitud": acc})
    print(f"  {t:.0%}  |  {cobertura:6.1%}  |  {acc:6.1%}")

# %% 8. Guardar plantas.keras, clases.json, plantas.tflite y reporte
modelo.save(SALIDA / "plantas.keras")
(SALIDA / "clases.json").write_text(json.dumps(clases, ensure_ascii=False, indent=2), encoding="utf-8")

# TFLite con cuantización dinámica (~4 veces más ligero) para servidores con poca RAM (Render)
try:
    conv = tf.lite.TFLiteConverter.from_keras_model(modelo)
except Exception:
    modelo.export(str(DESTINO / "savedmodel"))
    conv = tf.lite.TFLiteConverter.from_saved_model(str(DESTINO / "savedmodel"))
conv.optimizations = [tf.lite.Optimize.DEFAULT]
(SALIDA / "plantas.tflite").write_bytes(conv.convert())

import keras

reporte = {
    "tensorflow": tf.__version__, "keras": keras.__version__,
    "clases": len(clases), "excluidas": excluidas, "fotos": totales,
    "exactitud_test": exactitud, "top3_test": top3, "umbral": tabla_umbral,
}
(SALIDA / "reporte.json").write_text(json.dumps(reporte, ensure_ascii=False, indent=2), encoding="utf-8")
print("\nGuardado en", SALIDA, "->", sorted(p.name for p in SALIDA.iterdir()))
print(f"IMPORTANTE: instala en tu backend tensorflow=={tf.__version__} para cargar plantas.keras sin errores.")

# %% 9. (Solo Colab) Copiar resultados a Drive y descargarlos
if EN_COLAB:
    destino_drive = CARPETA_DRIVE / "salida"
    shutil.copytree(SALIDA, destino_drive, dirs_exist_ok=True)
    print("Copiado a Drive:", destino_drive)
    from google.colab import files
    shutil.make_archive(str(TRABAJO / "modelo_garden"), "zip", SALIDA)
    files.download(str(TRABAJO / "modelo_garden.zip"))
