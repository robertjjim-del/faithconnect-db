-- Undo 2026-12-24_model_corrections.sql.
--
-- It works only while the corrected tables are still empty, and stops otherwise,
-- because the old structure cannot hold some of the records the new one allows.
-- Everything runs in one transaction, so an error leaves the database unchanged.

BEGIN;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM public.address
        UNION ALL SELECT 1 FROM public.individual_compliance
        UNION ALL SELECT 1 FROM public.partymode_of_contact
        UNION ALL SELECT 1 FROM public.partyrelationship
        UNION ALL SELECT 1 FROM public.partyroleassignment
        UNION ALL SELECT 1 FROM public.partyservice
        UNION ALL SELECT 1 FROM public.partyserviceschedule
        UNION ALL SELECT 1 FROM public.party_religiousprofile
        UNION ALL SELECT 1 FROM public.activitiesassignment
        UNION ALL SELECT 1 FROM public.activityassignment_individual
        UNION ALL SELECT 1 FROM public.userpartymapping
    ) THEN
        RAISE EXCEPTION 'The corrected tables now hold records, so the undo would lose data. Nothing was changed.';
    END IF;
END $$;

-- 8
ALTER TABLE public.pincode_lookup
    ADD CONSTRAINT pincode_lookup_citynamecode_countrycode_statecode_fkey1
        FOREIGN KEY (citynamecode, countrycode, statecode)
        REFERENCES public.city_lookup (citynamecode, countrycode, statecode)
        ON UPDATE RESTRICT ON DELETE RESTRICT;
ALTER TABLE public.party
    ADD CONSTRAINT party_operation_status_fkey1
        FOREIGN KEY (operation_status) REFERENCES public.ref_status (statusid)
        ON UPDATE RESTRICT ON DELETE RESTRICT,
    ADD CONSTRAINT party_partytypeid_fkey1
        FOREIGN KEY (partytypeid) REFERENCES public.ref_partytype (partytypeid)
        ON UPDATE RESTRICT ON DELETE RESTRICT;

-- 7
ALTER TABLE public.activitiesassignment
    ALTER COLUMN activitiesassignmentid DROP IDENTITY;
ALTER TABLE public.party_religiousprofile
    ALTER COLUMN party_religiousprofileid DROP IDENTITY;
ALTER TABLE public.partyserviceschedule
    DROP CONSTRAINT partyserviceschedule_servicescheduleid_key,
    ALTER COLUMN servicescheduleid DROP IDENTITY;
ALTER TABLE public.partyservice
    DROP CONSTRAINT partyservice_serviceid_key,
    ALTER COLUMN serviceid DROP IDENTITY;
ALTER TABLE public.partyroleassignment
    DROP CONSTRAINT partyroleassignment_partyroleassignment_key,
    ALTER COLUMN partyroleassignment DROP IDENTITY;
ALTER TABLE public.partyrelationship
    DROP CONSTRAINT partyrelationship_partyrelationshipid_key,
    ALTER COLUMN partyrelationshipid DROP IDENTITY;
ALTER TABLE public.partymode_of_contact
    DROP CONSTRAINT partymode_of_contact_contactid_key,
    ALTER COLUMN contactid DROP IDENTITY;
ALTER TABLE public.individual_compliance
    DROP CONSTRAINT individual_compliance_individualcomplianceid_key,
    ALTER COLUMN individualcomplianceid DROP IDENTITY;
ALTER TABLE public.address
    DROP CONSTRAINT address_addressid_key,
    ALTER COLUMN addressid DROP IDENTITY;

-- 6
DELETE FROM public.partycontacttype WHERE contacttypeid BETWEEN 1 AND 7;

-- 5
DROP INDEX public.tenant_slug_lower_key;
ALTER TABLE public.tenant ALTER COLUMN slug DROP NOT NULL;
ALTER TABLE public.userapp
    DROP CONSTRAINT userapp_username_key,
    ALTER COLUMN username DROP NOT NULL;

-- 4
ALTER TABLE public.party_religiousprofile
    DROP CONSTRAINT party_religiousprofile_religionid_fkey,
    DROP CONSTRAINT party_religiousprofile_pkey,
    ALTER COLUMN party_religiousprofileid TYPE character(18),
    ADD CONSTRAINT party_religiousprofile_pkey
        PRIMARY KEY (party_religiousprofileid, partyid, denominationid, religionid);

-- 3
ALTER TABLE public.address DROP COLUMN partyid;

-- 2
ALTER TABLE public.userpartymapping DROP CONSTRAINT userpartymapping_partyid_fkey;

-- 1
ALTER TABLE public.activityassignment_individual
    DROP CONSTRAINT activityassignment_individual_pkey,
    ALTER COLUMN assignmentdate DROP NOT NULL,
    ADD CONSTRAINT activityassignment_individual_pkey PRIMARY KEY (activitiesassignmentid);

COMMIT;
