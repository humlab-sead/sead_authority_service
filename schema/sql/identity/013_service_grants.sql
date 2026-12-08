-- SIMS: database access for the Authority Service role
-- Lets `sead_authority` read, add and change identity records. It gets no DELETE:
-- the service never deletes them.
--
-- Does nothing in a database server without that role, such as a local or test
-- database. Create the role first if the service is to connect as it. This file
-- can be run again, for example after the role has been created.

do $$
begin
    if not exists (select 1 from pg_roles where rolname = 'sead_authority') then
        raise notice 'role sead_authority does not exist, no identity grants made';
        return;
    end if;

    grant usage on schema sead_identity to sead_authority;
    grant select, insert, update on all tables in schema sead_identity to sead_authority;
    -- Covers tables that later migrations create, when run by the same role as this file.
    alter default privileges in schema sead_identity grant select, insert, update on tables to sead_authority;
end
$$;
