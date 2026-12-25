-- Undo 2026-12-24_audit_fields.sql.
--
-- WARNING: this deletes the history of who created and changed each record.
-- Go back to the earlier version of the backend first, because the newer one
-- needs these columns.
-- Everything runs in one transaction, so an error leaves the database unchanged.

BEGIN;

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
                DROP COLUMN createddate,
                DROP COLUMN createdby,
                DROP COLUMN lastupdateddate,
                DROP COLUMN lastupdatedby', table_name);
    END LOOP;
END $$;

-- These four keep the date column they had before.
ALTER TABLE public.tenant
    DROP COLUMN createdby, DROP COLUMN lastupdateddate, DROP COLUMN lastupdatedby;
ALTER TABLE public.userapp
    DROP COLUMN createdby, DROP COLUMN lastupdateddate, DROP COLUMN lastupdatedby;
ALTER TABLE public.password_reset_tokens
    DROP COLUMN createdby, DROP COLUMN lastupdateddate, DROP COLUMN lastupdatedby;
ALTER TABLE public.party_directorychoice
    DROP COLUMN createddate, DROP COLUMN createdby, DROP COLUMN lastupdatedby;

COMMIT;
