-- DO NOT RUN. It undoes 2026-12-23_multi_church_members.sql, which was never
-- applied to the live database.
--
-- WARNING: this deletes all memberships, and the link from each address and
-- role to its church. It stops without changing anything if a rota slot has more
-- than one row, or if userpartymapping has rows, because the old structure
-- cannot hold them.

BEGIN;

ALTER TABLE public.individual_compliance
    ALTER COLUMN individualcomplianceid DROP IDENTITY;
ALTER TABLE public.partymode_of_contact
    ALTER COLUMN contactid DROP IDENTITY;
ALTER TABLE public.address
    ALTER COLUMN addressid DROP IDENTITY;
ALTER TABLE public.partyroleassignment
    ALTER COLUMN partyroleassignment DROP IDENTITY;

ALTER TABLE public.userpartymapping
    DROP CONSTRAINT userpartymapping_partyid_fkey,
    DROP COLUMN role_id,
    ADD COLUMN ref_accessroleid uuid NOT NULL;
COMMENT ON TABLE public.userpartymapping IS 'Mapping linking system users to parties and access roles.';

-- The four rows are exactly as they were on the live database on 2026-12-23.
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

DROP VIEW public.individual_compliance_current;

ALTER TABLE public.activityassignment_individual
    DROP CONSTRAINT activityassignment_individual_pkey,
    ADD CONSTRAINT activityassignment_individual_pkey PRIMARY KEY (activitiesassignmentid),
    ALTER COLUMN assignmentdate DROP NOT NULL;

ALTER TABLE public.address DROP COLUMN partyid;

ALTER TABLE public.partyroleassignment
    DROP COLUMN organisationpartyid,
    DROP COLUMN tenantid;

DROP TABLE public.partymembership;

ALTER TABLE public.party
    DROP CONSTRAINT party_partyid_tenantid_key,
    ALTER COLUMN tenantid DROP NOT NULL;

COMMIT;
