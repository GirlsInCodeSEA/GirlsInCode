-- Coordinator (organiser) accounts, kept separate from competitor accounts in `users`.
-- Run once in the Supabase SQL editor. Safe to re-run.
-- New coordinators start as 'pending' until an owner (an email in ADMIN_EMAILS) approves them.
-- Owner emails are approved automatically when they create their coordinator account.
BEGIN;

CREATE TABLE IF NOT EXISTS public.coordinators (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at    timestamptz NOT NULL DEFAULT now(),
    email         text NOT NULL,
    name          text NOT NULL,
    password_hash text NOT NULL,
    status        text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    reviewed_by   text,
    reviewed_at   timestamptz
);
CREATE UNIQUE INDEX IF NOT EXISTS coordinators_email_unique ON public.coordinators (lower(email));

-- No policies: only the server's service key can read or write coordinator accounts.
ALTER TABLE public.coordinators ENABLE ROW LEVEL SECURITY;

COMMIT;
