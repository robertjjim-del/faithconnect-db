-- Undo 2026-12-25_children_on_rota.sql.
--
-- It stops if a job is open to under 18s or a parent has answered, because undoing it
-- would lose that. Everything runs in one transaction, so an error leaves the database
-- unchanged.

BEGIN;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM public.activitiesassignment WHERE openunder18)
        OR EXISTS (
            SELECT 1 FROM public.activityassignment_individual WHERE isaccepted IS NOT NULL
        )
    THEN
        RAISE EXCEPTION 'Jobs for under 18s or answers exist, so the undo would lose data. Nothing was changed.';
    END IF;
END $$;

ALTER TABLE public.activityassignment_individual
    DROP CONSTRAINT activityassignment_individual_answer_check,
    DROP COLUMN answeredby,
    DROP COLUMN answereddate,
    DROP COLUMN isaccepted;

ALTER TABLE public.activitiesassignment DROP COLUMN openunder18;

COMMIT;
