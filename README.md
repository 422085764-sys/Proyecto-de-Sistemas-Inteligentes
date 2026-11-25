
# Garden Together

Identificador de plantas con aprendizaje automático. La persona toma o sube una foto, un modelo entrenado en Python reconoce la especie y la interfaz muestra sus cuidados: luz, riego, temperatura, humedad, maceta, suelo, advertencias, toxicidad y dónde colocarla.

## Estructura

```
garden-together/
├── frontend/                 Interfaz web (HTML, CSS y JavaScript sin frameworks)
│   ├── index.html
│   ├── css/estilos.css
│   └── js/app.js             Lógica; se conecta con la API o entra en modo demo
├── backend/                  API en Python con FastAPI
│   ├── main.py               Rutas /api/...
│   ├── modelo.py             Carga del modelo (Keras o TFLite) y predicción
│   ├── base_datos.py         Supabase o archivos JSON locales
│   ├── requirements.txt      Todas las dependencias (app, entrenamiento y herramientas)
│   ├── requirements-render.txt  Dependencias del servidor en Render (sin TensorFlow)
│   └── .env.example
├── modelo/                   Modelo entrenado: plantas.tflite, clases.json, reporte y gráficas
├── data/
│   ├── Datos plantas.xlsx    Catálogo editable, con los datos de las visitas a 5 viveros
│   └── plantas.json          Catálogo que lee la app (se genera desde el Excel)
├── Imagenes/                 Fotos limpias, una carpeta por planta (las usa el entrenamiento)
├── supabase/esquema.sql      Tablas de la base de datos
├── entrenamiento/            Scripts para preparar las fotos y entrenar el modelo
│   ├── limpiar_imagenes.py   Limpia las fotos sin procesar y las agrupa por planta en Imagenes/
│   ├── revisar_imagenes.py   Valida las fotos de Imagenes/
│   └── entrenar_modelo.py    Entrena el modelo (local, o Google Colab con el .ipynb)
├── herramientas/             Scripts que no entrenan el modelo
│   ├── excel_a_json.py       Convierte data/Datos plantas.xlsx en data/plantas.json
│   └── subir_plantas_supabase.py
└── render.yaml               Configuración para publicarlo en Render
```

## Cómo replicar el proyecto en tu computadora

Los comandos se escriben en una terminal, dentro de la carpeta del proyecto, salvo que se diga otra cosa. En Windows hay dos versiones cuando cambian: **CMD** y **PowerShell**.

### 1. Requisitos

- **Git** — https://git-scm.com
- **Python 3.12** — https://www.python.org/downloads/ (es la versión probada; 3.13 también sirve, pero TensorFlow 2.21 no funciona con 3.14).
  En Windows, al instalar marca *Add python.exe to PATH*. Para comprobarlo:
  ```
  py -3.12 --version        (Windows)
  python3.12 --version      (macOS / Linux)
  ```
- Unos **3 GB libres** de disco (TensorFlow pesa cerca de 1 GB instalado y las fotos unos 700 MB).

### 2. Descargar el proyecto

```
git clone <URL del repositorio>
cd <carpeta que se creó>
```

### 3. Crear y activar el entorno virtual

El entorno virtual guarda las librerías del proyecto sin mezclarlas con el resto de tu computadora.

**Windows.** TensorFlow instala archivos con rutas muy largas y Windows falla si pasan de 260 caracteres. Por eso conviene crear el entorno en una **ruta corta fuera del proyecto**, por ejemplo `C:\venvs\garden-together`:

```
py -3.12 -m venv C:\venvs\garden-together
```

Activarlo (hay que hacerlo cada vez que abras una terminal nueva):

```
CMD:         C:\venvs\garden-together\Scripts\activate.bat
PowerShell:  C:\venvs\garden-together\Scripts\Activate.ps1
```

Si PowerShell dice que *la ejecución de scripts está deshabilitada*, usa CMD, o permite scripts solo para esa ventana con `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` y vuelve a activarlo.

**macOS / Linux:**

```
python3.12 -m venv venv
source venv/bin/activate
```

Sabrás que está activo porque la línea de la terminal empieza con el nombre del entorno, por ejemplo `(garden-together)` o `(venv)`.

### 4. Instalar las dependencias

Con el entorno activo:

```
python -m pip install --upgrade pip
pip install -r backend/requirements.txt
```

Tarda varios minutos (TensorFlow es grande). Para comprobar que todo quedó:

```
python -c "import fastapi, tensorflow, PIL, sklearn, openpyxl; print('Listo')"
```

### 5. Correr la aplicación

```
uvicorn backend.main:app --reload
```

Abre http://localhost:8000. En **Ajustes** debe decir "Modelo: entrenado (N clases). Datos: local". Para detener el servidor, presiona `Ctrl + C`.

- El repositorio incluye el modelo ya entrenado en formato TFLite (`modelo/plantas.tflite`); no hace falta entrenar para usar la app. `plantas.keras` no se sube a git porque pesa 30 MB; se genera al entrenar.
- Sin modelo, el backend responde con predicciones aleatorias (modo demo) para poder probar la interfaz. Si abres `frontend/index.html` con doble clic y sin servidor, la página también funciona con datos simulados y muestra un sello de "Modo demo".
- La cámara del navegador solo funciona en `localhost` o en sitios con HTTPS. Desde el celular en la misma red, usa la opción "Subir una foto", que abre la cámara del teléfono.
- La documentación interactiva de la API queda en http://localhost:8000/docs.

### 6. Entrenar el modelo (opcional)

Las fotos ya limpias vienen en `Imagenes/`, una carpeta por planta. Con el entorno activo:

1. Revisa las fotos: `python entrenamiento/revisar_imagenes.py` — dice qué plantas entran al modelo (5 fotos o más) y si hay fotos dañadas o duplicadas.
2. Entrena: `python entrenamiento/entrenar_modelo.py` — tarda de 10 a 15 minutos en CPU y deja en `modelo/` los archivos `plantas.keras`, `plantas.tflite`, `clases.json`, `reporte.json`, `curvas.png` y `matriz_confusion.png`.
3. Actualiza el catálogo para que las plantas nuevas queden enlazadas al modelo: `python herramientas/excel_a_json.py`.
4. Reinicia el servidor. En Ajustes debe aparecer el nuevo número de clases.

Para usar el modelo en otra computadora, instala ahí la **misma versión** de TensorFlow que dice `modelo/reporte.json`.

**Agregar fotos nuevas.** Ponlas sin carpetas en `Imagenes antes de procesar/` (esa carpeta no se sube a git), con el nombre de la planta al inicio del archivo, por ejemplo `Aloe__foto123.jpg`. Luego `python entrenamiento/limpiar_imagenes.py --solo-ver` muestra qué haría, y sin `--solo-ver` descarta formatos inválidos, fotos dañadas, pequeñas o duplicadas y copia las válidas a `Imagenes/<Planta>/`.

**Google Colab.** Si prefieres entrenar con GPU, sube `entrenamiento/entrenar_modelo.ipynb` a Colab y sigue las instrucciones de su primera celda.

### 7. Editar el catálogo de cuidados (opcional)

La fuente del catálogo es `data/Datos plantas.xlsx`, con los datos registrados en las visitas a 5 viveros y completados con los cuidados de cada especie. Después de editarlo:

```
python herramientas/excel_a_json.py --solo-ver
python herramientas/excel_a_json.py
```

El primero muestra qué plantas cambian sin escribir nada; el segundo actualiza `data/plantas.json`. Si el Excel tiene un error (zona inválida, riego que no es número, id repetido), no escribe nada y dice en qué fila está.

### 8. Problemas comunes

| Síntoma | Solución |
|---|---|
| `"uvicorn" no se reconoce` o `No module named ...` | El entorno no está activo: actívalo (paso 3) |
| `No module named 'backend'` | La terminal no está en la carpeta del proyecto: entra con `cd` |
| `pip install tensorflow` falla con *No such file or directory* | Rutas largas en Windows: crea el entorno en una ruta corta (paso 3) |
| `No matching distribution found for tensorflow` | Estás usando Python 3.14: usa Python 3.12 |
| El botón ▶ de VS Code da `No module named 'PIL'` | VS Code usa otro Python. `Ctrl + Shift + P` → **Python: Select Interpreter** → elige el `python` del entorno (`...\garden-together\Scripts\python.exe` o `venv/bin/python`) |
| `address already in use` / puerto 8000 ocupado | Cierra el otro servidor o usa `uvicorn backend.main:app --reload --port 8001` |
| Word marca en rojo los documentos `.docx` | El idioma del documento está en inglés: selecciona todo → Revisar → Idioma → Español (México) |

## Base de datos con Supabase (opcional)

Sin Supabase la app guarda todo en archivos JSON en `data/`, suficiente para usarla en tu computadora.

Supabase ofrece un plan gratuito con Postgres para la información y un almacenamiento de archivos para las fotos, sin tarjeta de crédito. Los límites del plan gratuito son 500 MB de base de datos y 1 GB de archivos; el backend reduce cada foto a 800 px antes de subirla, así que caben varios miles. Un proyecto gratuito se pausa si pasa una semana sin uso; se reactiva desde el panel.

1. Crea una cuenta en supabase.com y un proyecto nuevo.
2. En SQL Editor pega y ejecuta `supabase/esquema.sql`.
3. Copia la **Project URL** (Project Settings > Data API, termina en `.supabase.co`, sin `/rest/v1/`) y una **secret key** (Project Settings > API Keys, empieza con `sb_secret_`). En proyectos antiguos sirve también la `service_role` key de la pestaña *Legacy*.
4. Copia `backend/.env.example` como `backend/.env` y pega esos datos.
5. Sube el catálogo: `python herramientas/subir_plantas_supabase.py`.
6. Reinicia el servidor. En Ajustes debe decir "Datos: supabase".

La secret key (o `service_role`) tiene acceso total. Solo va en `backend/.env`, que está en `.gitignore`. El navegador nunca se conecta directo a Supabase; todo pasa por la API.

## Rutas de la API

| Método | Ruta | Uso |
|---|---|---|
| GET | `/api/estado` | Si hay modelo cargado, con qué motor (keras o tflite) y qué base de datos se usa |
| POST | `/api/identificar` | Recibe `imagen` (multipart) y regresa las 3 especies más probables con su ficha, o `es_planta: false` |
| POST | `/api/escaneos/{id}/retro` | El usuario confirma o corrige la predicción |
| GET | `/api/plantas` | Catálogo completo |
| GET | `/api/plantas/{id}` | Una planta |
| GET / POST | `/api/jardin` | Plantas guardadas por el usuario |
| POST | `/api/jardin/{id}/regar` | Registra un riego |
| DELETE | `/api/jardin/{id}` | Quita una planta del jardín |

## Funciones de la interfaz

- Escaneo con cámara (tecla E para capturar), subida de archivo, arrastrar y soltar o pegar con Ctrl+V.
- Si la confianza del modelo queda debajo del umbral (60 % por defecto, ajustable), la interfaz no inventa una respuesta: muestra las tres opciones más parecidas para que la persona elija.
- Si la foto no es de una planta (clase `No_planta`), lo dice en lugar de mostrar una ficha.
- Botones "¿Acertó?" que guardan si la predicción fue correcta. Con eso puedes calcular la precisión con fotos reales (vista `precision_real` en Supabase) y juntar fotos etiquetadas para reentrenar.
- Mi Jardín con recordatorio de riego según los días de cada especie; la regadera del inventario registra el riego y la pala quita la planta.
- Mapa de Supervivencia: acomoda tus plantas por zona de luz (sol, luz indirecta, poca luz).
- Clima real en la barra superior con Open-Meteo, que es gratuito y no pide clave.

## Publicarlo en internet (opcional)

Para una presentación lo más seguro es correrlo en tu computadora. Para tener un enlace público, el repositorio ya incluye `render.yaml`:

1. En render.com: **New > Blueprint** y elige este repositorio de GitHub.
2. Render lee `render.yaml`: instala `backend/requirements-render.txt` (sin TensorFlow) y arranca con `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`.
3. Te pide `SUPABASE_URL` y `SUPABASE_KEY`: pégalas ahí (nunca en el código).
4. Al terminar, abre `https://<tu-servicio>.onrender.com/api/estado`: debe decir `"motor":"tflite"` y `"base_datos":"supabase"`.

En Render el modelo se sirve con `modelo/plantas.tflite` y LiteRT (`ai-edge-litert`), que usa unos 90 MB de RAM; TensorFlow completo pasa de 500 MB y no cabe en el plan gratuito. El disco de Render se borra en cada reinicio, por eso allá se necesita Supabase. El plan gratuito se duerme tras 15 minutos sin visitas y tarda cerca de un minuto en despertar.
