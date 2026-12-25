-- Special services: a service on one date only, and a name of the church's own.
--
-- Applied to the live database on 2026-12-25. Do not run it again.
-- To undo it, run 2026-12-25_special_services_undo.sql.
--
-- Everything runs in one transaction, so an error leaves the database unchanged.
-- It adds two columns. Every existing service stays weekly and keeps its name.

BEGIN;

ALTER TABLE public.partyserviceschedule
    -- Such as Christmas Service. Empty means the name of its type in ref_servicetype.
    ADD COLUMN servicename text,
    -- True for a service that takes place once, on `startdate`, which is also its `enddate`.
    ADD COLUMN isspecial boolean NOT NULL DEFAULT false,
    ADD CONSTRAINT partyserviceschedule_special_check CHECK (
        NOT isspecial OR (startdate IS NOT NULL AND enddate IS NOT NULL AND startdate = enddate)
    );

COMMIT;
