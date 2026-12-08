-- MIRA szakácskönyv: receptek tábla + privát Storage bucket a képeknek és a beolvasott eredetiknek
create table if not exists public.receptek (
  id               uuid primary key default gen_random_uuid(),
  cim              text not null,
  leiras           text,
  adag             int,
  ido_perc         int,
  hozzavalok       jsonb not null default '[]',   -- [{nev, mennyiseg}]
  lepesek          jsonb not null default '[]',   -- ["1. lépés", ...]
  cimkek           text[] not null default '{}',
  jegyzet          text,
  forras           text,
  kep_utvonal      text,                          -- Storage: receptek/kepek/...
  eredeti_utvonal  text,                          -- Storage: receptek/eredeti/... (több is, soronként)
  kedvenc          boolean not null default false,
  kereso           text,                          -- ékezet nélküli keresőszöveg (az app tölti)
  letrehozva       timestamptz not null default now(),
  modositva        timestamptz not null default now()
);
create index if not exists receptek_ido_idx on public.receptek (ido_perc);
create index if not exists receptek_cimkek_idx on public.receptek using gin (cimkek);

alter table public.receptek enable row level security;
-- nincs policy: csak a szerveroldali Secret key éri el
revoke all on public.receptek from anon, authenticated;

-- privát bucket (nem nyilvános képek)
insert into storage.buckets (id, name, public)
values ('receptek', 'receptek', false)
on conflict (id) do nothing;

-- 2. lépés (2026-12-07): kategória
alter table public.receptek add column if not exists kategoria text;
create index if not exists receptek_kategoria_idx on public.receptek (kategoria);

-- 3. lépés: a szerveroldali kulcs (service_role) jogosultsága – enélkül 403 hiba jön
grant select, insert, update, delete on public.receptek to service_role;
