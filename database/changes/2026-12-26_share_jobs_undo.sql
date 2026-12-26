-- Undo 2026-12-26_share_jobs.sql.
--
-- It stops if someone has answered, because undoing it would lose that.
-- Everything runs in one transaction, so an error leaves the database unchanged.

BEGIN;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM public.partyrelationship
        WHERE isparentsharing IS NOT NULL OR ischildsharing IS NOT NULL
    )
    THEN
        RAISE EXCEPTION 'People have answered, so the undo would lose data. Nothing was changed.';
    END IF;
END $$;

ALTER TABLE public.partyrelationship
    DROP COLUMN isparentsharing,
    DROP COLUMN ischildsharing;

COMMIT;
