-- MIRA: Utánanézek – Jegyzetfüzet
create table if not exists public.jegyzetek (
  id          uuid primary key default gen_random_uuid(),
  tema        text not null default 'Egyéb',
  cim         text not null,
  tartalom    text,                 -- markdown
  forrasok    text,                 -- soronként: 'url|cím'
  kereso      text,
  letrehozva  timestamptz not null default now(),
  modositva   timestamptz not null default now()
);
create index if not exists jegyzetek_tema_idx on public.jegyzetek (tema);
alter table public.jegyzetek enable row level security;
revoke all on public.jegyzetek from anon, authenticated;
grant select, insert, update, delete on public.jegyzetek to service_role;
