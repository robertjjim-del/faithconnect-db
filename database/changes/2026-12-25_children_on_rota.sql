-- Children on the rota: which jobs they can do, and a parent's answer.
--
-- Applied to the live database on 2026-12-25. Do not run it again.
-- To undo it, run 2026-12-25_children_on_rota_undo.sql.
--
-- Everything runs in one transaction, so an error leaves the database unchanged.
-- It adds four columns. Every existing job stays for adults only.

BEGIN;

ALTER TABLE public.activitiesassignment
    -- True if someone under 18 can be chosen for this job.
    ADD COLUMN openunder18 boolean NOT NULL DEFAULT false;

ALTER TABLE public.activityassignment_individual
    -- For someone under 18: whether a parent said yes. Empty until a parent answers.
    ADD COLUMN isaccepted boolean,
    ADD COLUMN answereddate timestamp with time zone,
    -- The `userapp.userid` of the parent who answered.
    ADD COLUMN answeredby uuid,
    ADD CONSTRAINT activityassignment_individual_answer_check CHECK (
        (isaccepted IS NULL) = (answereddate IS NULL)
    );

COMMIT;
