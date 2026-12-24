-- Undo 2026-12-24_one_person_one_record.sql.
--
-- It stops if an admin has decided anything, because undoing it would lose that.
-- It does not split people who were merged.
-- Everything runs in one transaction, so an error leaves the database unchanged.

BEGIN;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM public.party_notduplicate)
        OR EXISTS (SELECT 1 FROM public.party_merge)
        OR EXISTS (SELECT 1 FROM public.userapp_request)
        OR EXISTS (SELECT 1 FROM public.party_directorychoice WHERE needsconfirming)
    THEN
        RAISE EXCEPTION 'Decisions about duplicates are stored, so the undo would lose data. Nothing was changed.';
    END IF;
END $$;

DROP TABLE public.userapp_request;
DROP TABLE public.party_merge;
DROP TABLE public.party_notduplicate;
ALTER TABLE public.party_directorychoice DROP COLUMN needsconfirming;

COMMIT;
