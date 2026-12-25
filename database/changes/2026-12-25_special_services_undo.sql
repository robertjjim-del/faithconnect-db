-- Undo 2026-12-25_special_services.sql.
--
-- It stops if a special service or a name exists, because undoing it would lose them.
-- Everything runs in one transaction, so an error leaves the database unchanged.

BEGIN;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM public.partyserviceschedule WHERE isspecial OR servicename IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'Special services or names exist, so the undo would lose data. Nothing was changed.';
    END IF;
END $$;

ALTER TABLE public.partyserviceschedule
    DROP CONSTRAINT partyserviceschedule_special_check,
    DROP COLUMN isspecial,
    DROP COLUMN servicename;

COMMIT;
