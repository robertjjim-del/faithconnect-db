-- Undo 2026-12-24_rota_dates.sql.
--
-- It stops if any of the dates have been filled in, because undoing it would lose them.
-- Everything runs in one transaction, so an error leaves the database unchanged.

BEGIN;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM public.partyserviceschedule WHERE startdate IS NOT NULL OR enddate IS NOT NULL
        UNION ALL SELECT 1 FROM public.activitiesassignment WHERE enddate IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'Service or job dates exist, so the undo would lose data. Nothing was changed.';
    END IF;
END $$;

ALTER TABLE public.partyserviceschedule
    DROP CONSTRAINT partyserviceschedule_dates_check,
    DROP COLUMN startdate,
    DROP COLUMN enddate;
ALTER TABLE public.activitiesassignment DROP COLUMN enddate;

COMMIT;
