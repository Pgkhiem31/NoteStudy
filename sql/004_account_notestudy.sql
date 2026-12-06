-- Standalone account schema for Supabase. Existing single-user indexes stay intact.
begin;
create schema if not exists extensions;
create extension if not exists vector with schema extensions;
grant usage on schema extensions to authenticated;
set local search_path = public, extensions;
create schema if not exists notestudy_private;
revoke all on schema notestudy_private from public, anon, authenticated;

create table if not exists public.profiles (
    user_id uuid primary key references auth.users(id) on delete cascade,
    display_name text check (char_length(display_name) <= 120),
    avatar_url text check (char_length(avatar_url) <= 2048),
    created_at timestamptz not null default now()
);

create table if not exists public.ns_notes (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
    name text not null check (char_length(btrim(name)) between 1 and 120),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    deleting boolean not null default false,
    unique (user_id, id)
);

create table if not exists public.ns_files (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null default auth.uid(),
    note_id uuid not null,
    doc_id text not null check (doc_id ~ '^[a-f0-9]{64}$'),
    filename text not null,
    embedding_model text not null,
    status text not null default 'queued' check (status in ('queued', 'indexing', 'ready', 'error')),
    error text,
    document jsonb,
    attempt uuid,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    unique (user_id, note_id, doc_id),
    unique (user_id, note_id, id),
    foreign key (user_id, note_id) references public.ns_notes(user_id, id) on delete cascade
);

create table if not exists public.ns_chunks (
    user_id uuid not null default auth.uid(),
    note_id uuid not null,
    file_id uuid not null,
    chunk_id text not null,
    page_number integer not null check (page_number >= 1),
    chunk_index integer not null check (chunk_index >= 0),
    page_end integer check (page_end >= page_number),
    section_title text,
    chunk_strategy text not null check (chunk_strategy in ('fixed', 'recursive', 'structural', 'semantic')),
    content text not null,
    tokens text[] not null,
    term_freqs jsonb not null,
    doc_len integer not null check (doc_len >= 0),
    embedding vector(1536) not null,
    primary key (user_id, note_id, file_id, chunk_id),
    foreign key (user_id, note_id, file_id) references public.ns_files(user_id, note_id, id) on delete cascade
);

create table if not exists public.ns_exchanges (
    id bigint generated always as identity primary key,
    user_id uuid not null default auth.uid(),
    note_id uuid not null,
    question text not null,
    asked_at timestamptz not null default now(),
    answered_at timestamptz not null default now(),
    provider text not null check (provider in ('gemini', 'ollama')),
    answer jsonb not null,
    foreign key (user_id, note_id) references public.ns_notes(user_id, id) on delete cascade
);

create index if not exists ns_notes_owner_updated_idx on public.ns_notes (user_id, updated_at desc, id);
create index if not exists ns_files_note_model_idx on public.ns_files (user_id, note_id, embedding_model, status, created_at);
create index if not exists ns_exchanges_note_history_idx on public.ns_exchanges (user_id, note_id, id desc);
create index if not exists ns_exchanges_provider_history_idx on public.ns_exchanges (user_id, note_id, provider, id desc);
-- Exact cosine ranking over the note prefiltered by the chunk primary-key prefix.

do $$
declare relation text;
begin
    foreach relation in array array['profiles', 'ns_notes', 'ns_files', 'ns_chunks', 'ns_exchanges'] loop
        execute format('alter table public.%I enable row level security', relation);
        execute format('revoke all on public.%I from public, anon, authenticated', relation);
        execute format('grant select, insert, update, delete on public.%I to authenticated', relation);
        execute format('drop policy if exists own_rows on public.%I', relation);
        execute format(
            'create policy own_rows on public.%I for all to authenticated using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()))',
            relation
        );
    end loop;
end $$;
revoke all on sequence public.ns_exchanges_id_seq from public, anon;
grant usage on sequence public.ns_exchanges_id_seq to authenticated;

create or replace function notestudy_private.create_profile()
returns trigger language plpgsql security definer set search_path = '' as $$
begin
    insert into public.profiles (user_id, display_name, avatar_url)
    values (new.id,
            left(coalesce(new.raw_user_meta_data->>'full_name', new.raw_user_meta_data->>'name'), 120),
            left(coalesce(new.raw_user_meta_data->>'avatar_url', new.raw_user_meta_data->>'picture'), 2048))
    on conflict (user_id) do nothing;
    return new;
end $$;
revoke all on function notestudy_private.create_profile() from public, anon, authenticated;
drop trigger if exists notestudy_create_profile on auth.users;
create trigger notestudy_create_profile after insert on auth.users
for each row execute function notestudy_private.create_profile();

insert into public.profiles (user_id, display_name, avatar_url, created_at)
select id, left(coalesce(raw_user_meta_data->>'full_name', raw_user_meta_data->>'name'), 120),
       left(coalesce(raw_user_meta_data->>'avatar_url', raw_user_meta_data->>'picture'), 2048), created_at
from auth.users on conflict (user_id) do nothing;

create or replace function notestudy_private.touch_row()
returns trigger language plpgsql set search_path = '' as $$
begin
    new.updated_at := now();
    return new;
end $$;

create or replace function notestudy_private.touch_parent()
returns trigger language plpgsql set search_path = '' as $$
begin
    if tg_op = 'DELETE' then
        update public.ns_notes set updated_at = now() where id = old.note_id and user_id = old.user_id;
        return old;
    end if;
    update public.ns_notes set updated_at = now() where id = new.note_id and user_id = new.user_id;
    return new;
end $$;

drop trigger if exists ns_touch_note on public.ns_notes;
create trigger ns_touch_note before update on public.ns_notes
for each row execute function notestudy_private.touch_row();
drop trigger if exists ns_touch_file on public.ns_files;
create trigger ns_touch_file before update on public.ns_files
for each row execute function notestudy_private.touch_row();
drop trigger if exists ns_touch_note_file on public.ns_files;
create trigger ns_touch_note_file after insert or delete on public.ns_files
for each row execute function notestudy_private.touch_parent();
drop trigger if exists ns_touch_note_exchange on public.ns_exchanges;
create trigger ns_touch_note_exchange after insert or update or delete on public.ns_exchanges
for each row execute function notestudy_private.touch_parent();

insert into storage.buckets (id, name, public)
values ('notestudy-documents', 'notestudy-documents', false)
on conflict (id) do update set public = false;

-- This policy is restrictive so a wider policy for other app buckets cannot expose this bucket.
drop policy if exists ns_storage_boundary on storage.objects;
create policy ns_storage_boundary on storage.objects as restrictive for all to public
using (
    bucket_id <> 'notestudy-documents'
    or (storage.foldername(name))[1] = (select auth.uid()::text)
)
with check (
    bucket_id <> 'notestudy-documents'
    or (
        (storage.foldername(name))[1] = (select auth.uid()::text)
        and cardinality(storage.foldername(name)) = 2
        and exists (
            select 1 from public.ns_notes n
            where n.user_id = (select auth.uid()) and n.id::text = (storage.foldername(objects.name))[2]
              and not n.deleting
            for share
        )
    )
);
drop policy if exists ns_storage_owner on storage.objects;
create policy ns_storage_owner on storage.objects for all to authenticated
using (bucket_id = 'notestudy-documents' and (storage.foldername(name))[1] = (select auth.uid()::text))
with check (bucket_id = 'notestudy-documents' and (storage.foldername(name))[1] = (select auth.uid()::text));

create or replace function notestudy_private.require_storage_cleanup()
returns trigger language plpgsql set search_path = '' as $$
begin
    if exists (
        select 1 from storage.objects
        where bucket_id = 'notestudy-documents'
          and name like old.user_id::text || '/' || old.id::text || '/%'
    ) then
        raise exception 'Delete the note objects through the Storage API first' using errcode = '23503';
    end if;
    return old;
end $$;
drop trigger if exists ns_require_storage_cleanup on public.ns_notes;
create trigger ns_require_storage_cleanup before delete on public.ns_notes
for each row execute function notestudy_private.require_storage_cleanup();

create or replace function public.ns_commit_index(
    p_note_id uuid, p_attempt uuid, p_doc_id text, p_filename text, p_title text, p_tags text[],
    p_page_count integer, p_blank_pages integer[], p_chunks jsonb, p_chunking_version text,
    p_embedding_model text
) returns table (
    doc_id text, filename text, title text, tags text[], page_count integer, blank_pages integer[],
    chunk_count integer, chunking_version text, uploaded_at timestamptz, is_duplicate boolean
)
language plpgsql security invoker set search_path = pg_catalog, public, extensions as $$
declare selected public.ns_files; metadata jsonb;
begin
    -- Keep the file and all its chunks consistent with the background job claim.
    perform 1 from public.ns_notes
    where id = p_note_id and user_id = (select auth.uid()) and not deleting for update;
    if not found then return; end if;
    select f.* into selected from public.ns_files f
    where f.note_id = p_note_id and f.user_id = (select auth.uid()) and f.doc_id = p_doc_id
      and f.embedding_model = p_embedding_model and f.status = 'indexing' and f.attempt = p_attempt for update;
    if not found then return; end if;

    delete from public.ns_chunks c
    where c.user_id = selected.user_id and c.note_id = p_note_id and c.file_id = selected.id;
    insert into public.ns_chunks (
        user_id, note_id, file_id, chunk_id, page_number, chunk_index, page_end, section_title,
        chunk_strategy, content, embedding, tokens, term_freqs, doc_len
    )
    select selected.user_id, p_note_id, selected.id, c.chunk_id, c.page_number, c.chunk_index,
           c.page_end, c.section_title, c.chunk_strategy, c.content, c.embedding::vector(1536),
           c.tokens, c.term_freqs, c.doc_len
    from jsonb_to_recordset(p_chunks) as c(
        chunk_id text, page_number integer, chunk_index integer, page_end integer, section_title text,
        chunk_strategy text, content text, embedding text, tokens text[], term_freqs jsonb, doc_len integer
    );
    metadata := jsonb_build_object(
        'doc_id', p_doc_id, 'filename', p_filename, 'title', p_title, 'tags', p_tags,
        'page_count', p_page_count, 'blank_pages', p_blank_pages, 'chunk_count', jsonb_array_length(p_chunks),
        'chunking_version', p_chunking_version, 'uploaded_at', selected.created_at
    );
    update public.ns_files set document = metadata, status = 'ready', error = null, attempt = null
    where id = selected.id and user_id = selected.user_id;
    update public.ns_notes set updated_at = now() where id = p_note_id and user_id = selected.user_id;
    return query select p_doc_id, p_filename, p_title, p_tags, p_page_count, p_blank_pages,
                        jsonb_array_length(p_chunks), p_chunking_version, selected.created_at, false;
end $$;

create or replace function public.ns_search_vector(
    p_note_id uuid, p_embedding_model text, query_embedding vector(1536), match_count integer,
    filter_doc_id text, filter_filename text, filter_tags text[]
) returns table (chunk_id text, doc_id text, filename text, page_number integer,
                 chunk_index integer, content text, similarity double precision)
language sql stable security invoker set search_path = pg_catalog, public, extensions as $$
    select c.chunk_id, f.doc_id, f.filename, c.page_number, c.chunk_index, c.content,
           1 - (c.embedding <=> query_embedding)
    from public.ns_chunks c join public.ns_files f
      on (f.user_id, f.note_id, f.id) = (c.user_id, c.note_id, c.file_id)
    where c.user_id = (select auth.uid()) and c.note_id = p_note_id
      and f.embedding_model = p_embedding_model and f.status = 'ready'
      and (filter_doc_id is null or f.doc_id = filter_doc_id)
      and (filter_filename is null or f.filename = filter_filename)
      and (filter_tags is null or f.document->'tags' @> to_jsonb(filter_tags))
    order by c.embedding <=> query_embedding, c.chunk_id
    limit greatest(0, least(match_count, 100));
$$;

create or replace function public.ns_list_chunks(
    p_note_id uuid, p_embedding_model text, filter_doc_id text, filter_filename text,
    filter_tags text[], page_limit integer, page_offset integer
) returns table (chunk_id text, doc_id text, filename text, page_number integer,
                 chunk_index integer, content text, term_freqs jsonb, doc_len integer)
language sql stable security invoker set search_path = '' as $$
    select c.chunk_id, f.doc_id, f.filename, c.page_number, c.chunk_index, c.content, c.term_freqs, c.doc_len
    from public.ns_chunks c join public.ns_files f
      on (f.user_id, f.note_id, f.id) = (c.user_id, c.note_id, c.file_id)
    where c.user_id = (select auth.uid()) and c.note_id = p_note_id
      and f.embedding_model = p_embedding_model and f.status = 'ready'
      and (filter_doc_id is null or f.doc_id = filter_doc_id)
      and (filter_filename is null or f.filename = filter_filename)
      and (filter_tags is null or f.document->'tags' @> to_jsonb(filter_tags))
    order by f.filename, f.doc_id, c.page_number, c.chunk_index, c.chunk_id
    limit greatest(0, least(page_limit, 2000)) offset greatest(0, page_offset);
$$;

revoke all on function public.ns_commit_index(uuid, uuid, text, text, text, text[], integer, integer[], jsonb, text, text) from public, anon;
revoke all on function public.ns_search_vector(uuid, text, vector, integer, text, text, text[]) from public, anon;
revoke all on function public.ns_list_chunks(uuid, text, text, text, text[], integer, integer) from public, anon;
grant execute on function public.ns_commit_index(uuid, uuid, text, text, text, text[], integer, integer[], jsonb, text, text) to authenticated;
grant execute on function public.ns_search_vector(uuid, text, vector, integer, text, text, text[]) to authenticated;
grant execute on function public.ns_list_chunks(uuid, text, text, text, text[], integer, integer) to authenticated;
commit;
