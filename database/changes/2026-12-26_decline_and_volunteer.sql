-- Decline and volunteer: why someone can't do a job, which jobs members can offer to do,
-- and their offers.
--
-- Applied to the live database on 2026-12-26.
-- Run it after 2026-12-25_children_on_rota.sql, and before the app that needs it.
-- To undo it, run 2026-12-26_decline_and_volunteer_undo.sql.
--
-- Everything runs in one transaction, so an error leaves the database unchanged.
-- It adds two columns and one empty table. No job is open to volunteers until an admin
-- opens it.

BEGIN;

-- Adults can now decline too, so isaccepted = false no longer means only a parent's no.
ALTER TABLE public.activityassignment_individual
    -- Why the job was declined. Only admins and the person who wrote it see it.
    ADD COLUMN declinenote character varying(300),
    ADD CONSTRAINT activityassignment_individual_note_check CHECK (
        declinenote IS NULL OR isaccepted IS FALSE
    );

ALTER TABLE public.activitiesassignment
    -- True if members can offer to do this job when nobody is on it.
    ADD COLUMN opentovolunteers boolean NOT NULL DEFAULT false;

-- A member offers to do a job on one date. An admin approves, and only then is the
-- member put on the rota, in activityassignment_individual. createdby is the member.
CREATE TABLE public.activityassignment_offer (
    activitiesassignmentid integer NOT NULL,
    partyid                integer NOT NULL,
    assignmentdate         date NOT NULL,
    offernote              character varying(300),
    -- Empty until an admin answers.
    isapproved             boolean,
    createddate            timestamp with time zone DEFAULT now(),
    createdby              uuid,
    lastupdateddate        timestamp with time zone,
    lastupdatedby          uuid,
    CONSTRAINT activityassignment_offer_pkey
        PRIMARY KEY (activitiesassignmentid, partyid, assignmentdate),
    CONSTRAINT activityassignment_offer_activitiesassignmentid_fkey
        FOREIGN KEY (activitiesassignmentid)
        REFERENCES public.activitiesassignment (activitiesassignmentid)
        ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT activityassignment_offer_partyid_fkey
        FOREIGN KEY (partyid) REFERENCES public.party (partyid)
        ON UPDATE RESTRICT ON DELETE CASCADE
);

COMMENT ON TABLE public.activityassignment_offer IS
    'Offers by members to do a job on a given date, and the answer of an admin.';

-- As for every other table, only the backend can read it.
ALTER TABLE public.activityassignment_offer ENABLE ROW LEVEL SECURITY;

COMMIT;
