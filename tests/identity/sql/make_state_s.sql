-- Puts a copy of SEAD into the state that the backfill requires (state S).
--
-- FOR DISPOSABLE DATABASES ONLY. It changes column defaults and sequences.
--
--   psql -X -v ON_ERROR_STOP=1 -d <disposable database> -f tests/identity/sql/make_state_s.sql
--
-- Takes the tracked tables and their UUID columns from tbl_tracked_entity_types. It drops the
-- defaults of their ID and UUID columns, and resets each sequence that belongs to another table:
-- an empty table gets 1 next, any other table gets the highest ID plus 1.

begin;

do $$
declare
    tracked record;
    owned record;
    id_column text;
    highest bigint;
begin
    for tracked in select table_name, uuid_column_name from public.tbl_tracked_entity_types loop
        select a.attname into strict id_column
        from pg_index i
        join pg_attribute a on a.attrelid = i.indrelid and a.attnum = any (i.indkey)
        where i.indrelid = format('public.%I', tracked.table_name)::regclass and i.indisprimary;

        execute format(
            'alter table public.%I alter column %I drop default, alter column %I drop default',
            tracked.table_name, id_column, tracked.uuid_column_name
        );
    end loop;

    for owned in
        select s.oid::regclass as sequence_name, t.relname as table_name, a.attname as column_name
        from pg_class s
        join pg_namespace n on n.oid = s.relnamespace
        join pg_depend d on d.classid = 'pg_class'::regclass and d.objid = s.oid
            and d.refclassid = 'pg_class'::regclass and d.deptype in ('a', 'i')
        join pg_class t on t.oid = d.refobjid
        join pg_attribute a on a.attrelid = t.oid and a.attnum = d.refobjsubid
        where s.relkind = 'S' and n.nspname = 'public'
            and t.relname not in (select table_name from public.tbl_tracked_entity_types)
    loop
        execute format('select max(%I) from public.%I', owned.column_name, owned.table_name) into highest;
        perform setval(owned.sequence_name, greatest(coalesce(highest, 1), 1), coalesce(highest, 0) >= 1);
    end loop;
end
$$;

commit;
