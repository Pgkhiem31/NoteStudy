-- Saved quizzes, flashcards and mind maps of a note. Run after 004; safe to run again.
begin;
create table if not exists public.ns_study (
    id bigint generated always as identity primary key,
    user_id uuid not null default auth.uid(),
    note_id uuid not null,
    kind text not null check (kind in ('quiz', 'flashcards', 'mindmap')),
    created_at timestamptz not null default now(),
    result jsonb not null,
    foreign key (user_id, note_id) references public.ns_notes(user_id, id) on delete cascade
);
create index if not exists ns_study_note_history_idx on public.ns_study (user_id, note_id, id desc);

alter table public.ns_study enable row level security;
revoke all on public.ns_study from public, anon, authenticated;
grant select, insert, delete on public.ns_study to authenticated;
drop policy if exists own_rows on public.ns_study;
create policy own_rows on public.ns_study for all to authenticated
using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
revoke all on sequence public.ns_study_id_seq from public, anon;
grant usage on sequence public.ns_study_id_seq to authenticated;
commit;
