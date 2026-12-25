-- Make ref_role the only role table.
--
-- Applied to the live database on 2026-12-24. Do not run it again.
--
-- Changes two things and nothing else:
--   * userpartymapping points to ref_role instead of ref_accessrole
--   * the unused table ref_accessrole is deleted
--
-- Everything runs in one transaction, so an error leaves the database unchanged.
-- It stops if userpartymapping has rows, instead of guessing their roles.
-- To undo it, run 2026-12-24_one_role_table_undo.sql.

BEGIN;

ALTER TABLE public.userpartymapping
    DROP COLUMN ref_accessroleid,
    ADD COLUMN role_id integer NOT NULL,
    ADD CONSTRAINT userpartymapping_role_id_fkey
        FOREIGN KEY (role_id) REFERENCES public.ref_role (roleid)
        ON UPDATE RESTRICT ON DELETE RESTRICT;
COMMENT ON TABLE public.userpartymapping IS 'Mapping linking system users to parties, with a role from ref_role.';

DROP TABLE public.ref_accessrole;

COMMIT;
