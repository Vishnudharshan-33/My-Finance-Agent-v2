-- Expense Tracker v2 - migration 002: which account / card paid for each transaction.
--
-- Run ONCE in Supabase -> SQL Editor -> New query -> paste -> Run.
-- Safe to run again: both statements are "if not exists".
--
-- This is the only schema change the app needs on top of 001_init_v2.sql.
-- (New categories like Rent / Credit Card Bill / EMI need nothing: `category` is free text.)

alter table public.v2_transactions
  add column if not exists account text;      -- e.g. 'HDFC ••1234', 'ICICI Card ••4321', 'Cash'

create index if not exists v2_tx_account_idx
  on public.v2_transactions (account);

-- Make PostgREST (the API the app talks to) notice the new column straight away.
notify pgrst, 'reload schema';

-- ---------------------------------------------------------------------------
-- Optional check - should return one row saying: account | text
-- select column_name, data_type
--   from information_schema.columns
--  where table_schema = 'public' and table_name = 'v2_transactions' and column_name = 'account';
