-- Ejecuta este script en Supabase > SQL Editor > New query

create table if not exists plantas (
  id                text primary key,          -- ej. 'monstera_deliciosa'
  clase_modelo      text unique,               -- nombre exacto de la carpeta del dataset
  nombre_comun      text not null,
  nombre_cientifico text not null,
  descripcion       text,
  luz               text,
  agua              text,
  riego_dias        int,                       -- cada cuántos días regar (aprox.)
  temperatura       text,
  humedad           text,
  maceta            text,
  suelo             text,
  advertencias      text[] default '{}',
  ubicacion         text,
  zona              text check (zona in ('sol', 'indirecta', 'sombra')),
  toxicidad         text,
  dificultad        text,
  imagen_url        text
);

-- Cada foto que se analiza. Sirve para el reporte (precisión real) y para
-- juntar fotos nuevas con su etiqueta correcta y reentrenar después.
create table if not exists escaneos (
  id          uuid primary key default gen_random_uuid(),
  planta_id   text references plantas(id),
  confianza   real,
  imagen_url  text,
  correcta    boolean,                         -- lo marca el usuario
  planta_real text references plantas(id),
  creado      timestamptz default now()
);

create table if not exists jardin (
  id           uuid primary key default gen_random_uuid(),
  planta_id    text references plantas(id) not null,
  apodo        text,
  ultimo_riego date default current_date,
  agregada     timestamptz default now()
);

-- Seguridad: activamos RLS sin políticas públicas. Solo el backend, que usa la
-- service_role key, puede leer y escribir. El navegador nunca habla directo con Supabase.
alter table plantas  enable row level security;
alter table escaneos enable row level security;
alter table jardin   enable row level security;

-- Bucket público para las fotos (lectura pública, escritura solo desde el backend)
insert into storage.buckets (id, name, public)
values ('escaneos', 'escaneos', true)
on conflict (id) do nothing;

-- Vista útil para el reporte: precisión según las confirmaciones de los usuarios
create or replace view precision_real as
select planta_id,
       count(*) filter (where correcta is not null)  as confirmados,
       round(avg(case when correcta then 1.0 else 0.0 end) filter (where correcta is not null) * 100, 1) as precision_pct
from escaneos
group by planta_id;
