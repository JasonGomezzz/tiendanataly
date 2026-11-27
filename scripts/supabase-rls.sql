-- Supabase: cierra la API pública (REST y GraphQL) sobre las tablas de la tienda.
--
-- Django es el dueño de los datos y se conecta con su propio usuario (postgres), que es dueño de las tablas:
-- RLS no lo afecta. La tienda NO usa la API de Supabase, así que nadie más debe leer ni escribir:
--   1. RLS activo en todas las tablas del esquema public, SIN políticas → con la llave publishable/anon no se ve nada.
--   2. Sin permisos para los roles anon y authenticated (ni en tablas ni en secuencias, tampoco en las futuras).
--   3. Un disparador de eventos activa RLS en cada tabla nueva (las que creen futuras migraciones de Django).
--
-- Es idempotente: se puede correr las veces que haga falta. Córrelo:
--   - una vez al crear el proyecto (scripts/migrar-a-supabase.sh ya lo hace),
--   - después de cada despliegue que traiga migraciones nuevas (el disparador ya las cubre; correrlo de nuevo
--     lo verifica y repara si algo quedó sin RLS),
--   - después de restaurar un respaldo en Supabase.
-- Uso: psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f scripts/supabase-rls.sql
-- Debe correrlo el mismo usuario con el que se conecta Django (postgres): es quien crea las tablas.

begin;

-- 1) RLS en todas las tablas existentes de public.
do $$
declare
  tabla regclass;
begin
  for tabla in
    select c.oid::regclass
    from pg_class c
    join pg_namespace n on n.oid = c.relnamespace
    where n.nspname = 'public' and c.relkind in ('r', 'p')
  loop
    execute format('alter table %s enable row level security', tabla);
  end loop;
end $$;

-- 2) Sin permisos para los roles de la API de Supabase (en un Postgres común no existen y se omite).
do $$
declare
  rol text;
begin
  foreach rol in array array['anon', 'authenticated'] loop
    if exists (select 1 from pg_roles where rolname = rol) then
      execute format('revoke all on all tables in schema public from %I', rol);
      execute format('revoke all on all sequences in schema public from %I', rol);
      -- Lo que cree este mismo usuario más adelante (migraciones) tampoco les da permisos.
      execute format('alter default privileges in schema public revoke all on tables from %I', rol);
      execute format('alter default privileges in schema public revoke all on sequences from %I', rol);
    end if;
  end loop;
end $$;

-- 3) RLS automático en tablas nuevas. La función vive fuera de public: así no queda expuesta por la API.
create schema if not exists seguridad;
revoke all on schema seguridad from public;

create or replace function seguridad.rls_automatico()
returns event_trigger
language plpgsql
as $$
declare
  cmd record;
begin
  for cmd in
    select * from pg_event_trigger_ddl_commands()
    where command_tag in ('CREATE TABLE', 'CREATE TABLE AS', 'SELECT INTO')
      and object_type in ('table', 'partitioned table')
      and schema_name = 'public'
  loop
    execute format('alter table if exists %s enable row level security', cmd.object_identity);
  end loop;
end $$;

drop event trigger if exists rls_automatico_en_public;
create event trigger rls_automatico_en_public
  on ddl_command_end
  when tag in ('CREATE TABLE', 'CREATE TABLE AS', 'SELECT INTO')
  execute function seguridad.rls_automatico();

commit;

-- Verificación: las dos consultas deben devolver 0.
select count(*) as tablas_sin_rls
from pg_class c
join pg_namespace n on n.oid = c.relnamespace
where n.nspname = 'public' and c.relkind in ('r', 'p') and not c.relrowsecurity;

select count(*) as politicas_en_public from pg_policies where schemaname = 'public';
