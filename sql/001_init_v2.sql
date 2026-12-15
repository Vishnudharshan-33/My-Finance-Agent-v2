-- Expense Tracker v2 schema. Separate tables (v2_ prefix) so the old
-- Telegram-based project's data is completely untouched, even in the same
-- Supabase project.

create table if not exists public.v2_transactions (
  id              uuid primary key default gen_random_uuid(),
  amount          numeric(12,2) not null check (amount > 0),
  direction       text not null default 'debit' check (direction in ('debit','credit')),
  merchant        text,
  merchant_key    text,
  category        text,              -- for debits: Dining/Groceries/.../Investment
                                      -- for credits: Salary / Reimbursement / Other Income
  target_category text,              -- only set when category='Reimbursement': which expense category it offsets
  note            text,
  status          text not null default 'pending' check (status in ('pending','categorized','ignored')),
  source          text not null default 'upload' check (source in ('sms_xml','csv','pdf','manual')),
  auto_categorized boolean not null default false,
  raw_text        text,
  dedup_hash      text unique,       -- prevents double-counting re-uploaded files
  txn_at          timestamptz not null default now(),
  received_month  text,              -- 'YYYY-MM' the reimbursement/credit actually landed, set by user
  created_at      timestamptz not null default now()
);
create index if not exists v2_tx_txn_at_idx  on public.v2_transactions (txn_at desc);
create index if not exists v2_tx_status_idx  on public.v2_transactions (status);
create index if not exists v2_tx_category_idx on public.v2_transactions (category);

create table if not exists public.v2_merchant_rules (
  merchant_key text primary key,
  category     text not null,
  hits         int  not null default 1,
  updated_at   timestamptz not null default now()
);

create table if not exists public.v2_budgets (
  category      text primary key,
  monthly_limit numeric(12,2) not null check (monthly_limit > 0)
);

create table if not exists public.v2_uploads (
  id          uuid primary key default gen_random_uuid(),
  filename    text,
  file_hash   text unique,          -- same file uploaded twice is a no-op, not a duplicate-import
  kind        text,                 -- sms_xml | csv | pdf
  row_count   int,
  imported_at timestamptz not null default now()
);

alter table public.v2_transactions   enable row level security;
alter table public.v2_merchant_rules enable row level security;
alter table public.v2_budgets        enable row level security;
alter table public.v2_uploads        enable row level security;

grant usage on schema public to service_role;
grant all on all tables in schema public to service_role;
grant all on all sequences in schema public to service_role;
alter default privileges in schema public grant all on tables to service_role;
