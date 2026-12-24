-- Undoes 2026-12-24_one_role_table.sql.
-- Not run. Kept in case the change has to be reversed.
-- It stops without changing anything if userpartymapping has rows.

BEGIN;

ALTER TABLE public.userpartymapping
    DROP COLUMN role_id,
    ADD COLUMN ref_accessroleid uuid NOT NULL;
COMMENT ON TABLE public.userpartymapping IS 'Mapping linking system users to parties and access roles.';

-- The four rows are exactly as they were on the live database on 2026-12-24.
CREATE TABLE public.ref_accessrole (
    ref_accessroleid character(18) NOT NULL,
    ref_accessroledesc character(18),
    CONSTRAINT ref_accessrole_pkey PRIMARY KEY (ref_accessroleid)
);
COMMENT ON TABLE public.ref_accessrole IS 'Reference lookup of application access roles such as Admin, Coordinator, Volunteer / Viewer, and Read Only.';
ALTER TABLE public.ref_accessrole ENABLE ROW LEVEL SECURITY;
INSERT INTO public.ref_accessrole (ref_accessroleid, ref_accessroledesc) VALUES
    ('1', 'Admin'),
    ('2', 'Coordinator'),
    ('3', 'Volunteer ☑ Viewer'),
    ('4', 'Read Only');

COMMIT;
