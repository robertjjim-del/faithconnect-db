-- Undo 2026-12-26_guests.sql.
--
-- It stops if there are guests, because undoing it would lose them.
-- Everything runs in one transaction, so an error leaves the database unchanged.

BEGIN;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM public.guest) THEN
        RAISE EXCEPTION 'Guests exist, so the undo would lose data. Nothing was changed.';
    END IF;
END $$;

DROP TABLE public.activityassignment_guest;
DROP TABLE public.guest;

ALTER TABLE public.ref_activitytype DROP COLUMN allowsguests;

COMMIT;
