-- Undo 2026-12-26_relatives.sql.
--
-- It stops if someone has added a relative, because undoing it would lose that.
-- Everything runs in one transaction, so an error leaves the database unchanged.

BEGIN;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM public.partyrelationship
        WHERE relationshiptypeid BETWEEN 21 AND 25 OR relationname IS NOT NULL
    )
    THEN
        RAISE EXCEPTION 'Relatives exist, so the undo would lose data. Nothing was changed.';
    END IF;
END $$;

ALTER TABLE public.partyrelationship DROP COLUMN relationname;

DELETE FROM public.ref_relationshiptype WHERE relationshiptypeid BETWEEN 21 AND 25;

COMMIT;
