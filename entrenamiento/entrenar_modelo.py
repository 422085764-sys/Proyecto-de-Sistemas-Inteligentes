# %% [markdown]
# # Entrenamiento del clasificador de plantas (Google Colab)
#
# Cómo usarlo:
# 1. En Colab: Archivo > Subir cuaderno no acepta .py, así que crea un cuaderno nuevo
#    y copia cada bloque "# %%" en una celda (o súbelo a VS Code, que lo abre como cuaderno).
# 2. Entorno de ejecución > Cambiar tipo de entorno > GPU T4.
# 3. Ejecuta las celdas en orden. Al final descarga plantas.keras y clases.json
#    y cópialos a la carpeta modelo/ del proyecto.
#
# Técnica: transfer learning. Usamos EfficientNetB0 ya entrenada con ImageNet
# (1.2 millones de fotos) y solo le enseñamos a distinguir nuestras plantas.
# Con eso bastan unos cientos de fotos por clase y 20-40 minutos de GPU.

# %%
!pip -q install kagglehub

# %% Descargar el dataset
# Dataset sugerido: "House Plant Species" de Kaggle (47 especies de interior, ~14 mil fotos).
# Si el identificador cambió, búscalo en kaggle.com y pega aquí el nuevo.
# Kaggle pide iniciar sesión: sube tu kaggle.json o define KAGGLE_USERNAME y KAGGLE_KEY.
import kagglehub
ruta_descarga = kagglehub.dataset_download("kacpergregorowicz/house-plant-species")
print(ruta_descarga)

# %% Revisar las carpetas (cada carpeta = una clase)
import os
from pathlib import Path

def encontrar_raiz(ruta):
    """Baja por carpetas hasta encontrar la que contiene las carpetas de clases."""
    ruta = Path(ruta)
    while True:
        subs = [d for d in ruta.iterdir() if d.is_dir()]
        if len(subs) == 1:
            ruta = subs[0]
        else:
            return ruta

ORIGEN = encontrar_raiz(ruta_descarga)
for d in sorted(ORIGEN.iterdir()):
    if d.is_dir():
        print(f"{len(list(d.glob('*'))):5d}  {d.name}")

# %% Elegir las clases
# Con 20 días, conviene empezar con 10-15 especies. Copia aquí los nombres EXACTOS
# de las carpetas de arriba. Deja la lista vacía para usar todas.
# Estos nombres también van en el campo "clase_modelo" de data/plantas.json.
CLASES_ELEGIDAS = [
    "Monstera Deliciosa (Monstera deliciosa)",
    "Pothos (Ivy arum)",
    "Snake plant (Sanseviera)",
    "Aloe Vera",
    "Peace lily",
    "ZZ Plant (Zamioculcas zamiifolia)",
    "Jade plant (Crassula ovata)",
    "Rubber Plant (Ficus elastica)",
    "Poinsettia (Euphorbia pulcherrima)",
    "Christmas Cactus (Schlumbergera bridgesii)",
]
FOTOS_MAX_POR_CLASE = 400   # equilibra clases y acelera el entrenamiento

# %% Limpiar y dividir en entrenamiento / validación / prueba (70 / 15 / 15)
import random, shutil
from PIL import Image

random.seed(42)
DESTINO = Path("/content/dataset")
shutil.rmtree(DESTINO, ignore_errors=True)
clases = CLASES_ELEGIDAS or sorted(d.name for d in ORIGEN.iterdir() if d.is_dir())
faltan = [c for c in clases if not (ORIGEN / c).exists()]
assert not faltan, f"Estas carpetas no existen, revisa los nombres: {faltan}"

for clase in clases:
    validas = []
    for f in (ORIGEN / clase).iterdir():
        try:
            with Image.open(f) as im:
                im.verify()          # descarta archivos corruptos o que no son imagen
            validas.append(f)
        except Exception:
            pass
    random.shuffle(validas)
    validas = validas[:FOTOS_MAX_POR_CLASE]
    n = len(validas)
    cortes = {"train": validas[: int(n * .70)],
              "val":   validas[int(n * .70): int(n * .85)],
              "test":  validas[int(n * .85):]}
    for parte, archivos in cortes.items():
        carpeta = DESTINO / parte / clase
        carpeta.mkdir(parents=True, exist_ok=True)
        for f in archivos:
            Image.open(f).convert("RGB").save(carpeta / (f.stem + ".jpg"), "JPEG", quality=90)
    print(f"{clase}: {n} fotos")

# %% Cargar los datos
import tensorflow as tf

TAM = (224, 224)
LOTE = 32
cargar = lambda parte, mezclar: tf.keras.utils.image_dataset_from_directory(
    DESTINO / parte, image_size=TAM, batch_size=LOTE, shuffle=mezclar,
    class_names=clases, label_mode="int")

ds_train = cargar("train", True).prefetch(tf.data.AUTOTUNE)
ds_val = cargar("val", False).prefetch(tf.data.AUTOTUNE)
ds_test = cargar("test", False)

# %% Construir el modelo
aumento = tf.keras.Sequential([           # variaciones aleatorias para que generalice mejor
    tf.keras.layers.RandomFlip("horizontal"),
    tf.keras.layers.RandomRotation(0.1),
    tf.keras.layers.RandomZoom(0.15),
    tf.keras.layers.RandomContrast(0.15),
    tf.keras.layers.RandomBrightness(0.15),
], name="aumento")

base = tf.keras.applications.EfficientNetB0(include_top=False, weights="imagenet", input_shape=TAM + (3,))
base.trainable = False                    # fase 1: congelada

entradas = tf.keras.Input(shape=TAM + (3,))
x = aumento(entradas)
x = base(x, training=False)               # EfficientNet ya normaliza internamente (entrada 0-255)
x = tf.keras.layers.GlobalAveragePooling2D()(x)
x = tf.keras.layers.Dropout(0.3)(x)
salidas = tf.keras.layers.Dense(len(clases), activation="softmax")(x)
modelo = tf.keras.Model(entradas, salidas)

modelo.compile(optimizer=tf.keras.optimizers.Adam(1e-3),
               loss="sparse_categorical_crossentropy", metrics=["accuracy"])

callbacks = [tf.keras.callbacks.EarlyStopping(patience=4, restore_best_weights=True),
             tf.keras.callbacks.ModelCheckpoint("/content/plantas.keras", save_best_only=True)]

# %% Fase 1: entrenar solo la capa final
hist1 = modelo.fit(ds_train, validation_data=ds_val, epochs=12, callbacks=callbacks)

# %% Fase 2: ajuste fino de las últimas capas de EfficientNet
base.trainable = True
for capa in base.layers[:-40]:
    capa.trainable = False
for capa in base.layers:                  # BatchNorm congeladas evitan que se desajuste
    if isinstance(capa, tf.keras.layers.BatchNormalization):
        capa.trainable = False

modelo.compile(optimizer=tf.keras.optimizers.Adam(1e-5),
               loss="sparse_categorical_crossentropy", metrics=["accuracy"])
hist2 = modelo.fit(ds_train, validation_data=ds_val, epochs=15, callbacks=callbacks)

# %% Evaluación con el conjunto de prueba (estas son las cifras para tu reporte)
import numpy as np
import matplotlib.pyplot as plt
from sklearn.metrics import classification_report, confusion_matrix, ConfusionMatrixDisplay

y_real = np.concatenate([y.numpy() for _, y in ds_test])
y_pred = np.argmax(modelo.predict(ds_test), axis=1)
print(classification_report(y_real, y_pred, target_names=clases, digits=3))

fig, ax = plt.subplots(figsize=(10, 10))
ConfusionMatrixDisplay(confusion_matrix(y_real, y_pred), display_labels=clases).plot(
    ax=ax, xticks_rotation=90, colorbar=False, cmap="Greens")
plt.tight_layout(); plt.savefig("/content/matriz_confusion.png", dpi=150); plt.show()

# Curvas de aprendizaje
acc = hist1.history["accuracy"] + hist2.history["accuracy"]
val = hist1.history["val_accuracy"] + hist2.history["val_accuracy"]
plt.figure(figsize=(7, 4))
plt.plot(acc, label="entrenamiento"); plt.plot(val, label="validación")
plt.axvline(len(hist1.history["accuracy"]) - 0.5, ls="--", c="gray")
plt.xlabel("época"); plt.ylabel("exactitud"); plt.legend(); plt.tight_layout()
plt.savefig("/content/curvas.png", dpi=150); plt.show()

# %% Guardar y descargar
import json
modelo.save("/content/plantas.keras")
Path("/content/clases.json").write_text(json.dumps(clases, ensure_ascii=False, indent=2), encoding="utf-8")

from google.colab import files
for f in ["plantas.keras", "clases.json", "matriz_confusion.png", "curvas.png"]:
    files.download(f"/content/{f}")
