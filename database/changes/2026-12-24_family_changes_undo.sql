-- Undo 2026-12-24_family_changes.sql.
--
-- It stops if a request is waiting, because undoing it would lose the request.
-- Everything runs in one transaction, so an error leaves the database unchanged.

BEGIN;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM public.party_changerequest) THEN
        RAISE EXCEPTION 'Family changes are waiting for approval, so the undo would lose data. Nothing was changed.';
    END IF;
END $$;

DROP TABLE public.party_changerequest;

COMMIT;
