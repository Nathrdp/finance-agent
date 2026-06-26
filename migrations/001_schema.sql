-- ============================================================
-- Finance Agent — Schema inicial (Supabase / PostgreSQL)
-- ============================================================

-- Perfil financeiro (salário)
create table if not exists financial_profile (
  phone       text primary key,
  salary      numeric(10,2),
  updated_at  timestamptz default now()
);

-- Contas fixas (faculdade, aluguel, assinaturas)
create table if not exists fixed_bills (
  id       bigserial primary key,
  phone    text not null,
  name     text not null,
  amount   numeric(10,2) not null,
  due_day  int,           -- dia do mês do vencimento (ex: 10)
  active   boolean default true,
  unique(phone, name)
);

-- Orçamentos por categoria
create table if not exists budgets (
  id            bigserial primary key,
  phone         text not null,
  category      text not null,
  monthly_limit numeric(10,2) not null,
  unique(phone, category)
);

-- Cartões de crédito (2 cartões)
create table if not exists credit_cards (
  id           bigserial primary key,
  phone        text not null,
  name         text not null,   -- ex: "Nubank", "Inter"
  credit_limit numeric(10,2),
  closing_day  int,             -- dia de fechamento da fatura
  unique(phone, name)
);

-- Gastos avulsos
create table if not exists expenses (
  id          bigserial primary key,
  phone       text not null,
  amount      numeric(10,2) not null,
  description text not null,
  category    text not null default 'outros',
  card        text,             -- nome do cartão, se for no crédito
  created_at  timestamptz default now()
);

create index if not exists idx_expenses_phone_created
  on expenses (phone, created_at desc);
