-- Services and rotas: when a weekly service starts and stops, and when a job stops.
--
-- Run this BEFORE the app version that has the Services and rota screens.
-- To undo it, run 2026-12-24_rota_dates_undo.sql.
--
-- Everything runs in one transaction, so an error leaves the database unchanged.
-- It adds three empty columns. No existing record is changed.

BEGIN;

-- 1. The first and last date a weekly service can take place.
--    An empty start means the day the record was created. An empty end means it carries on.
ALTER TABLE public.partyserviceschedule
    ADD COLUMN startdate date,
    ADD COLUMN enddate date,
    ADD CONSTRAINT partyserviceschedule_dates_check CHECK (enddate >= startdate);

-- 2. The last date a job, such as Welcome Team, is needed at that service.
ALTER TABLE public.activitiesassignment ADD COLUMN enddate date;

COMMIT;
