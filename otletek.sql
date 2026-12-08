-- MIRA ötletfüzet
create table if not exists public.otletek (
  id          uuid primary key default gen_random_uuid(),
  cim         text not null,
  problema    text,
  megoldas    text,                 -- markdown
  cimkek      text[] not null default '{}',
  statusz     text not null default 'ötlet',   -- ötlet | bevált | nem vált be
  jegyzet     text,
  kereso      text,                 -- ékezet nélküli keresőszöveg (az app tölti)
  letrehozva  timestamptz not null default now(),
  modositva   timestamptz not null default now()
);
alter table public.otletek enable row level security;
revoke all on public.otletek from anon, authenticated;
grant select, insert, update, delete on public.otletek to service_role;
