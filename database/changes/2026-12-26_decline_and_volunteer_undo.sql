-- Undo 2026-12-26_decline_and_volunteer.sql.
--
-- It stops if anyone gave a reason, offered to do a job or opened one to volunteers,
-- because undoing it would lose that. Everything runs in one transaction, so an error leaves the database unchanged.

BEGIN;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM public.activityassignment_offer)
        OR EXISTS (SELECT 1 FROM public.activitiesassignment WHERE opentovolunteers)
        OR EXISTS (
            SELECT 1 FROM public.activityassignment_individual WHERE declinenote IS NOT NULL
        )
    THEN
        RAISE EXCEPTION 'Offers, reasons or open jobs exist, so the undo would lose data. Nothing was changed.';
    END IF;
END $$;

DROP TABLE public.activityassignment_offer;

ALTER TABLE public.activitiesassignment DROP COLUMN opentovolunteers;

ALTER TABLE public.activityassignment_individual
    DROP CONSTRAINT activityassignment_individual_note_check,
    DROP COLUMN declinenote;

COMMIT;
