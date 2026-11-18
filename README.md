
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
│   ├── modelo.py             Carga del modelo y predicción
│   ├── base_datos.py         Supabase o archivos JSON locales
│   ├── requirements.txt
│   └── .env.example
├── modelo/                   Aquí van plantas.keras y clases.json después de entrenar
├── data/plantas.json         Catálogo de plantas con sus cuidados
├── supabase/esquema.sql      Tablas de la base de datos
└── entrenamiento/
    ├── entrenar_modelo.py    Script para Google Colab
    └── subir_plantas_supabase.py
```

## Cómo correrlo en tu computadora

Necesitas **Python 3.12** (TensorFlow todavía no soporta 3.14).

En Windows crea el entorno en una **ruta corta fuera del proyecto**: TensorFlow trae archivos con rutas muy largas y, si el venv queda dentro de una carpeta larga, la instalación falla por el límite de 260 caracteres de Windows.

```powershell
py install 3.12
py -V:3.12 -m venv C:\Users\<tu_usuario>\venvs\garden-together
C:\Users\<tu_usuario>\venvs\garden-together\Scripts\Activate.ps1
pip install -r backend/requirements.txt
# Desde la carpeta del proyecto:
uvicorn backend.main:app --reload
```

En Mac/Linux: `python3.12 -m venv venv && source venv/bin/activate` y los mismos `pip install`.

Abre http://localhost:8000. Mientras no exista `modelo/plantas.keras`, el backend responde con predicciones aleatorias (modo demo) para que puedas probar toda la interfaz. Si abres `frontend/index.html` con doble clic y sin servidor, la página también funciona con datos simulados y muestra un sello de "Modo demo".

La cámara del navegador solo funciona en `localhost` o en sitios con HTTPS. Desde el celular en la misma red, usa la opción "Subir una foto", que abre la cámara del teléfono.

## Conectar el modelo entrenado

1. Revisa las fotos: `python entrenamiento/revisar_imagenes.py` (una carpeta por planta en `Imagenes/`; se entrenan las que tienen 5 fotos o más).
2. Entrena en local: `python entrenamiento/entrenar_modelo.py` (unos 10 minutos en CPU). Deja `plantas.keras`, `clases.json`, `plantas.tflite`, gráficas y `reporte.json` en `modelo/`. También existe `entrenar_modelo.ipynb` para Google Colab.
3. Si entrenas en otra máquina, instala en el backend la **misma versión** de TensorFlow que dice `modelo/reporte.json`.
4. Revisa que el campo `clase_modelo` de cada planta en `data/plantas.json` sea idéntico al nombre de su carpeta en `Imagenes/` (por ejemplo `Arbol_paraguas`).
5. Reinicia el servidor. En Ajustes debe aparecer "Modelo: entrenado".

Si prefieres PyTorch, solo cambia `backend/modelo.py`; el método `predecir` debe seguir regresando una lista de `{"clase", "confianza"}`.

## Base de datos con Supabase (gratis)

Supabase ofrece un plan gratuito con Postgres para la información y un almacenamiento de archivos para las fotos, sin tarjeta de crédito. Los límites del plan gratuito son 500 MB de base de datos y 1 GB de archivos; el backend reduce cada foto a 800 px antes de subirla, así que caben varios miles. Un proyecto gratuito se pausa si pasa una semana sin uso; se reactiva desde el panel.

1. Crea una cuenta en supabase.com y un proyecto nuevo.
2. En SQL Editor pega y ejecuta `supabase/esquema.sql`.
3. Copia la **Project URL** (Project Settings > Data API) y una **secret key** (Project Settings > API Keys, empieza con `sb_secret_`). En proyectos antiguos sirve también la `service_role` key de la pestaña *Legacy*.
4. Copia `backend/.env.example` como `backend/.env` y pega esos datos.
5. Sube el catálogo (97 plantas): `python entrenamiento/subir_plantas_supabase.py`.
6. Reinicia el servidor. En Ajustes debe decir "Datos: supabase".

La secret key (o `service_role`) tiene acceso total. Solo va en `backend/.env`, que está en `.gitignore`. El navegador nunca se conecta directo a Supabase; todo pasa por la API.

## Rutas de la API

| Método | Ruta | Uso |
|---|---|---|
| GET | `/api/estado` | Si hay modelo cargado y qué base de datos se usa |
| POST | `/api/identificar` | Recibe `imagen` (multipart) y regresa las 3 especies más probables con su ficha |
| POST | `/api/escaneos/{id}/retro` | El usuario confirma o corrige la predicción |
| GET | `/api/plantas` | Catálogo completo |
| GET | `/api/plantas/{id}` | Una planta |
| GET / POST | `/api/jardin` | Plantas guardadas por el usuario |
| POST | `/api/jardin/{id}/regar` | Registra un riego |
| DELETE | `/api/jardin/{id}` | Quita una planta del jardín |

La documentación interactiva queda en http://localhost:8000/docs.

## Funciones de la interfaz

- Escaneo con cámara (tecla E para capturar), subida de archivo, arrastrar y soltar o pegar con Ctrl+V.
- Si la confianza del modelo queda debajo del umbral (60 % por defecto, ajustable), la interfaz no inventa una respuesta: muestra las tres opciones más parecidas para que la persona elija.
- Botones "¿Acertó?" que guardan si la predicción fue correcta. Con eso puedes calcular la precisión con fotos reales (vista `precision_real` en Supabase) y juntar fotos etiquetadas para reentrenar.
- Mi Jardín con recordatorio de riego según los días de cada especie; la regadera del inventario registra el riego y la pala quita la planta.
- Mapa de Supervivencia: acomoda tus plantas por zona de luz (sol, luz indirecta, poca luz).
- Clima real en la barra superior con Open-Meteo, que es gratuito y no pide clave.

## Publicarlo en internet (opcional)

Para la presentación lo más seguro es correrlo en tu laptop. Para tener un enlace público, el repositorio ya incluye `render.yaml`:

1. En render.com: **New > Blueprint** y elige este repositorio de GitHub.
2. Render lee `render.yaml`: instala `backend/requirements-render.txt` (sin TensorFlow) y arranca con `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`.
3. Te pide `SUPABASE_URL` y `SUPABASE_KEY`: pégalas ahí (nunca en el código).
4. Al terminar, abre `https://<tu-servicio>.onrender.com/api/estado`: debe decir `"motor":"tflite"` y `"base_datos":"supabase"`.

En Render el modelo se sirve con `modelo/plantas.tflite` y LiteRT (`ai-edge-litert`), que usa unos 90 MB de RAM; TensorFlow completo pasa de 500 MB y no cabe en el plan gratuito. `plantas.tflite` y `clases.json` deben estar en git (`plantas.keras` no se sube). El disco de Render se borra en cada reinicio, por eso allá se necesita Supabase. El plan gratuito se duerme tras 15 minutos sin visitas y tarda cerca de un minuto en despertar.
