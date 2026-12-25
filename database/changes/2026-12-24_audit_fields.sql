-- Audit fields: who created and last changed each record, and when.
--
-- Applied to the live database on 2026-12-24. Do not run it again.
-- To undo it, run 2026-12-24_audit_fields_undo.sql.
--
-- Everything runs in one transaction, so an error leaves the database unchanged.
-- It only adds columns. No column is renamed or removed, and no record is changed.
--
--   createddate      when the record was added. New records get it automatically.
--   createdby        userapp.userid of the login that added it.
--   lastupdateddate  when it was last changed. Empty until the first change.
--   lastupdatedby    userapp.userid of the login that last changed it.
--
-- Existing records keep all of these empty, because their real values are not known.
-- The two "by" columns have no link to userapp, so the history survives when a
-- login is deleted.

BEGIN;

-- 1. The 30 tables with no audit fields get all four.
--    The default is set after the column is added, so that existing records are
--    not stamped with today's date.
DO $$
DECLARE
    table_name text;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'activitiesassignment',
        'activityassignment_individual',
        'address',
        'city_lookup',
        'country_lookup',
        'individual_compliance',
        'party',
        'party_religiousprofile',
        'partycontacttype',
        'partymode_of_contact',
        'partyrelationship',
        'partyroleassignment',
        'partyservice',
        'partyserviceschedule',
        'pincode_lookup',
        'ref_activitytype',
        'ref_compliancechecktype',
        'ref_dayofweek',
        'ref_individual_compliancecheck',
        'ref_partytype',
        'ref_relationshiptype',
        'ref_religion',
        'ref_role',
        'ref_servicetype',
        'ref_status',
        'ref_timeslot',
        'religious_denomination',
        'state_lookup',
        'user_tenants',
        'userpartymapping'
    ] LOOP
        EXECUTE format(
            'ALTER TABLE public.%I
                ADD COLUMN createddate timestamp with time zone,
                ADD COLUMN createdby uuid,
                ADD COLUMN lastupdateddate timestamp with time zone,
                ADD COLUMN lastupdatedby uuid', table_name);
        EXECUTE format(
            'ALTER TABLE public.%I ALTER COLUMN createddate SET DEFAULT now()', table_name);
    END LOOP;
END $$;

-- 2. Four tables already have one of the dates, so they get only the other three.
-- tenant already has createddate.
ALTER TABLE public.tenant
    ADD COLUMN createdby uuid,
    ADD COLUMN lastupdateddate timestamp with time zone,
    ADD COLUMN lastupdatedby uuid;

-- userapp already has createdate.
ALTER TABLE public.userapp
    ADD COLUMN createdby uuid,
    ADD COLUMN lastupdateddate timestamp with time zone,
    ADD COLUMN lastupdatedby uuid;

-- password_reset_tokens already has created_at.
ALTER TABLE public.password_reset_tokens
    ADD COLUMN createdby uuid,
    ADD COLUMN lastupdateddate timestamp with time zone,
    ADD COLUMN lastupdatedby uuid;

-- party_directorychoice already has updateddate.
ALTER TABLE public.party_directorychoice
    ADD COLUMN createddate timestamp with time zone,
    ADD COLUMN createdby uuid,
    ADD COLUMN lastupdatedby uuid;
ALTER TABLE public.party_directorychoice ALTER COLUMN createddate SET DEFAULT now();

COMMIT;
