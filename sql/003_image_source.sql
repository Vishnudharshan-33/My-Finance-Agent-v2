-- Expense Tracker v2 - migration 003: allow bill / receipt photos as a transaction source.
--
-- WHY: v2_transactions.source has a CHECK constraint that only lists 'sms_xml', 'csv', 'pdf' and
-- 'manual'. Saving a transaction read from a bill photo (source = 'image') would be rejected by
-- the database until the list includes 'image'.
--
-- Run ONCE in Supabase -> SQL Editor -> New query -> paste -> Run.
-- Safe to run again: it drops whatever CHECK constraint mentions "source" (whatever it is named)
-- and recreates it with the longer list. Existing rows are untouched.

do $$
declare c record;
begin
  for c in
    select con.conname
      from pg_constraint con
      join pg_class rel     on rel.oid = con.conrelid
      join pg_namespace ns  on ns.oid  = rel.relnamespace
     where ns.nspname = 'public'
       and rel.relname = 'v2_transactions'
       and con.contype = 'c'
       and pg_get_constraintdef(con.oid) ilike '%source%'
  loop
    execute format('alter table public.v2_transactions drop constraint %I', c.conname);
  end loop;
end $$;

alter table public.v2_transactions
  add constraint v2_transactions_source_check
  check (source in ('sms_xml', 'csv', 'pdf', 'image', 'manual', 'upload'));

-- Make PostgREST (the API the app talks to) notice the change straight away.
notify pgrst, 'reload schema';

-- ---------------------------------------------------------------------------
-- Optional check - should list the five-plus values including 'image':
-- select pg_get_constraintdef(oid)
--   from pg_constraint
--  where conrelid = 'public.v2_transactions'::regclass and conname = 'v2_transactions_source_check';
