-- MIRA: Nincs itthon Tibor – Házi tudástár
create table if not exists public.eszkozok (
  id          uuid primary key default gen_random_uuid(),
  nev         text not null,
  hely        text,
  cimkek      text[] not null default '{}',
  jegyzet     text,                 -- Tibor jegyzete: hogyan kell, gyakori hibák (markdown)
  kapcsolat   text,                 -- szerelő / szerviz
  kep_utvonal text,                 -- Storage: haztartas/kepek/...
  utmutatok   text,                 -- soronként: 'útvonal|fájlnév' (Storage: haztartas/utmutatok/...)
  kereso      text,
  letrehozva  timestamptz not null default now(),
  modositva   timestamptz not null default now()
);
alter table public.eszkozok enable row level security;
revoke all on public.eszkozok from anon, authenticated;
grant select, insert, update, delete on public.eszkozok to service_role;

insert into storage.buckets (id, name, public)
values ('haztartas', 'haztartas', false)
on conflict (id) do nothing;

-- 2026-12-07: több fotó eszközönként (soronként 'útvonal|felirat')
alter table public.eszkozok add column if not exists kepek text;
