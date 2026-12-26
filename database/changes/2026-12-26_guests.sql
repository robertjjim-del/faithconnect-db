-- Guests: speakers and others from outside the church who do a job on a date.
--
-- Applied to the live database on 2026-12-26. Do not run it again.
-- Run it after 2026-12-26_decline_and_volunteer.sql, and before the app that needs it.
-- To undo it, run 2026-12-26_guests_undo.sql.
--
-- Everything runs in one transaction, so an error leaves the database unchanged.
-- It adds two empty tables and one column. No person, login or rota changes.

BEGIN;

-- Guests are not in party, so they are never in the directory, a family or a list of logins.
CREATE TABLE public.guest (
    guestid         integer GENERATED ALWAYS AS IDENTITY,
    tenantid        uuid NOT NULL,
    guestname       character varying(100) NOT NULL,
    -- Such as "Grace Church, Croydon". Members see it.
    comesfrom       character varying(100),
    -- Only admins see it.
    phone           character varying(20),
    -- False once an admin removed a guest who is still on a rota from the past.
    islisted        boolean NOT NULL DEFAULT true,
    createddate     timestamp with time zone DEFAULT now(),
    createdby       uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby   uuid,
    CONSTRAINT guest_pkey PRIMARY KEY (guestid),
    CONSTRAINT guest_tenantid_fkey FOREIGN KEY (tenantid) REFERENCES public.tenant (tenantid)
        ON UPDATE RESTRICT ON DELETE CASCADE
);

COMMENT ON TABLE public.guest IS
    'People from outside the church who can be put on its rota. They have no login.';

CREATE TABLE public.activityassignment_guest (
    activitiesassignmentid integer NOT NULL,
    guestid                integer NOT NULL,
    assignmentdate         date NOT NULL,
    createddate            timestamp with time zone DEFAULT now(),
    createdby              uuid,
    lastupdateddate        timestamp with time zone,
    lastupdatedby          uuid,
    CONSTRAINT activityassignment_guest_pkey
        PRIMARY KEY (activitiesassignmentid, guestid, assignmentdate),
    CONSTRAINT activityassignment_guest_activitiesassignmentid_fkey
        FOREIGN KEY (activitiesassignmentid)
        REFERENCES public.activitiesassignment (activitiesassignmentid)
        ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT activityassignment_guest_guestid_fkey
        FOREIGN KEY (guestid) REFERENCES public.guest (guestid)
        ON UPDATE RESTRICT ON DELETE CASCADE
);

COMMENT ON TABLE public.activityassignment_guest IS
    'Guests who do an activity assignment on a given date.';

-- As for every other table, only the backend can read them.
ALTER TABLE public.guest ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.activityassignment_guest ENABLE ROW LEVEL SECURITY;

-- False for the jobs that need safeguarding checks, which a guest does not have here.
ALTER TABLE public.ref_activitytype
    ADD COLUMN allowsguests boolean NOT NULL DEFAULT true;

UPDATE public.ref_activitytype SET allowsguests = false, lastupdateddate = now()
WHERE activitytypeid IN (
    7,  -- Children's Group Teaching (Little Lambs)
    18, -- Children's Group Helper
    19  -- Safeguarding Officer (On Duty)
);

COMMIT;
