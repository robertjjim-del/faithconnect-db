-- Undo 2026-12-24_family_directory.sql.
--
-- It stops if family links, under-18 markers or privacy choices have been saved,
-- because undoing it would lose them.
-- Everything runs in one transaction, so an error leaves the database unchanged.

BEGIN;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM public.party_directorychoice
        UNION ALL SELECT 1 FROM public.party WHERE isunder18 IS NOT NULL
        UNION ALL SELECT 1 FROM public.partyrelationship WHERE relationshiptypeid IN (19, 20)
    ) THEN
        RAISE EXCEPTION 'Family directory records exist, so the undo would lose data. Nothing was changed.';
    END IF;
END $$;

DROP TABLE public.party_directorychoice;
ALTER TABLE public.party DROP COLUMN isunder18;
DELETE FROM public.ref_relationshiptype WHERE relationshiptypeid IN (19, 20);

COMMIT;
