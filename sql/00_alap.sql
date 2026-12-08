-- MIRA alap: titkosított belépési tokenek (pl. Kifli OAuth) – ELSŐKÉNT futtasd.
create table if not exists public.mira_tokenek (
  kulcs      text primary key,
  adat       text not null,                 -- Fernet-titkosítva (MIRA_TITOK)
  modositva  timestamptz not null default now()
);
alter table public.mira_tokenek enable row level security;
revoke all on public.mira_tokenek from anon, authenticated;
grant select, insert, update, delete on public.mira_tokenek to service_role;
