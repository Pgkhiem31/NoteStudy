-- Deleting a user in Supabase Auth failed with "permission denied for table ns_notes" when the user had notes:
-- the cascade deletes ns_files / ns_exchanges, whose trigger then updated ns_notes as supabase_auth_admin.
-- A row deleted by a cascade (trigger depth above 1) belongs to a note that is itself being deleted, so the
-- parent is not touched. Deleting one file or exchange directly still updates the note's updated_at.
create or replace function notestudy_private.touch_parent()
returns trigger language plpgsql set search_path = '' as $$
begin
    if tg_op = 'DELETE' then
        if pg_trigger_depth() = 1 then
            update public.ns_notes set updated_at = now() where id = old.note_id and user_id = old.user_id;
        end if;
        return old;
    end if;
    update public.ns_notes set updated_at = now() where id = new.note_id and user_id = new.user_id;
    return new;
end $$;
