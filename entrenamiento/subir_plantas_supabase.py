"""
Copia el catálogo de data/plantas.json a la tabla 'plantas' de Supabase.
Ejecútalo una vez después de correr supabase/esquema.sql, y otra vez cada que
edites el JSON:

    python entrenamiento/subir_plantas_supabase.py
"""
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from supabase import create_client

RAIZ = Path(__file__).resolve().parent.parent
load_dotenv(RAIZ / "backend" / ".env")

cliente = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
plantas = json.loads((RAIZ / "data" / "plantas.json").read_text(encoding="utf-8"))
cliente.table("plantas").upsert(plantas).execute()
print(f"{len(plantas)} plantas subidas")
