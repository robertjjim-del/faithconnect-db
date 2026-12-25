-- Correct the eight faults from the FaithConnect data model review, and nothing else.
--
-- Applied to the live database on 2026-12-24. Do not run it again.
-- To undo it, run 2026-12-24_model_corrections_undo.sql.
--
-- Everything runs in one transaction, so an error leaves the database unchanged.
-- No table is created or deleted, and no existing record is changed.

BEGIN;

-- Every table whose columns or keys change was empty on 2026-12-24.
-- Stop if one has gained records, instead of guessing values for them.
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
        RAISE EXCEPTION 'A table that should be empty now has records. Nothing was changed.';
    END IF;
END $$;

-- 1. Rotas: several people per slot, and the same slot on different dates.
ALTER TABLE public.activityassignment_individual
    ALTER COLUMN assignmentdate SET NOT NULL,
    DROP CONSTRAINT activityassignment_individual_pkey,
    ADD CONSTRAINT activityassignment_individual_pkey
        PRIMARY KEY (activitiesassignmentid, partyid, assignmentdate);

-- 2. Login links: the person must exist in party.
ALTER TABLE public.userpartymapping
    ADD CONSTRAINT userpartymapping_partyid_fkey
        FOREIGN KEY (partyid) REFERENCES public.party (partyid)
        ON UPDATE RESTRICT ON DELETE RESTRICT;

-- 3. Addresses: record whose address it is. A party can have several.
ALTER TABLE public.address
    ADD COLUMN partyid integer NOT NULL,
    ADD CONSTRAINT address_partyid_fkey
        FOREIGN KEY (partyid) REFERENCES public.party (partyid)
        ON UPDATE RESTRICT ON DELETE RESTRICT;

-- 4. Religious profiles: the denomination is optional, so it leaves the key.
--    The new link to ref_religion checks the religion when there is no denomination.
--    The id becomes a whole number, because text ids cannot be numbered automatically.
ALTER TABLE public.party_religiousprofile
    DROP CONSTRAINT party_religiousprofile_pkey,
    ALTER COLUMN denominationid DROP NOT NULL,
    ALTER COLUMN party_religiousprofileid TYPE integer USING party_religiousprofileid::integer,
    ADD CONSTRAINT party_religiousprofile_pkey PRIMARY KEY (party_religiousprofileid),
    ADD CONSTRAINT party_religiousprofile_religionid_fkey
        FOREIGN KEY (religionid) REFERENCES public.ref_religion (religionid)
        ON UPDATE RESTRICT ON DELETE RESTRICT;

-- 5. Usernames and church slugs: required and unique.
--    Capitals are ignored for slugs, as they are when the app looks one up.
ALTER TABLE public.userapp
    ALTER COLUMN username SET NOT NULL,
    ADD CONSTRAINT userapp_username_key UNIQUE (username);
ALTER TABLE public.tenant ALTER COLUMN slug SET NOT NULL;
CREATE UNIQUE INDEX tenant_slug_lower_key ON public.tenant (lower(slug));

-- 6. Contact types, as named in the table's own description.
INSERT INTO public.partycontacttype (contacttypeid, contacttype) VALUES
    (1, 'Email'),
    (2, 'Phone'),
    (3, 'Mobile'),
    (4, 'Website'),
    (5, 'Fax'),
    (6, 'Social Media'),
    (7, 'Postal Address');

-- 7. Number new records automatically, as party already does, and keep each id unique.
--    The existing keys and links stay as they are.
ALTER TABLE public.address
    ALTER COLUMN addressid ADD GENERATED ALWAYS AS IDENTITY,
    ADD CONSTRAINT address_addressid_key UNIQUE (addressid);
ALTER TABLE public.individual_compliance
    ALTER COLUMN individualcomplianceid ADD GENERATED ALWAYS AS IDENTITY,
    ADD CONSTRAINT individual_compliance_individualcomplianceid_key UNIQUE (individualcomplianceid);
ALTER TABLE public.partymode_of_contact
    ALTER COLUMN contactid ADD GENERATED ALWAYS AS IDENTITY,
    ADD CONSTRAINT partymode_of_contact_contactid_key UNIQUE (contactid);
ALTER TABLE public.partyrelationship
    ALTER COLUMN partyrelationshipid ADD GENERATED ALWAYS AS IDENTITY,
    ADD CONSTRAINT partyrelationship_partyrelationshipid_key UNIQUE (partyrelationshipid);
ALTER TABLE public.partyroleassignment
    ALTER COLUMN partyroleassignment ADD GENERATED ALWAYS AS IDENTITY,
    ADD CONSTRAINT partyroleassignment_partyroleassignment_key UNIQUE (partyroleassignment);
ALTER TABLE public.partyservice
    ALTER COLUMN serviceid ADD GENERATED ALWAYS AS IDENTITY,
    ADD CONSTRAINT partyservice_serviceid_key UNIQUE (serviceid);
ALTER TABLE public.partyserviceschedule
    ALTER COLUMN servicescheduleid ADD GENERATED ALWAYS AS IDENTITY,
    ADD CONSTRAINT partyserviceschedule_servicescheduleid_key UNIQUE (servicescheduleid);
-- These two already have a key on the id alone.
ALTER TABLE public.party_religiousprofile
    ALTER COLUMN party_religiousprofileid ADD GENERATED ALWAYS AS IDENTITY;
ALTER TABLE public.activitiesassignment
    ALTER COLUMN activitiesassignmentid ADD GENERATED ALWAYS AS IDENTITY;

-- 8. Drop the second copy of three links. The first copies stay.
ALTER TABLE public.party
    DROP CONSTRAINT party_operation_status_fkey1,
    DROP CONSTRAINT party_partytypeid_fkey1;
ALTER TABLE public.pincode_lookup
    DROP CONSTRAINT pincode_lookup_citynamecode_countrycode_statecode_fkey1;

COMMIT;
