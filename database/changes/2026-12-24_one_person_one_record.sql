-- One person, one record: what an admin decided about possible duplicates.
--
-- Applied to the live database on 2026-12-24. Do not run it again.
-- To undo it, run 2026-12-24_one_person_one_record_undo.sql.
--
-- Everything runs in one transaction, so an error leaves the database unchanged.
-- It adds three empty tables, and one column that is false for everyone.
-- No existing record is merged or changed.

BEGIN;

-- Someone else entered these choices before the person had a login. The person is
-- asked to check them, and this becomes false when they save their own.
ALTER TABLE public.party_directorychoice
    ADD COLUMN needsconfirming boolean NOT NULL DEFAULT false;

-- Two records that an admin says are different people, so nobody is asked again.
-- createdby is the admin.
CREATE TABLE public.party_notduplicate (
    partyid         integer NOT NULL,
    otherpartyid    integer NOT NULL,
    createddate     timestamp with time zone DEFAULT now(),
    createdby       uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby   uuid,
    CONSTRAINT party_notduplicate_pkey PRIMARY KEY (partyid, otherpartyid),
    -- Each pair is stored once, with the lower number first.
    CONSTRAINT party_notduplicate_order_check CHECK (partyid < otherpartyid),
    CONSTRAINT party_notduplicate_partyid_fkey
        FOREIGN KEY (partyid) REFERENCES public.party (partyid)
        ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT party_notduplicate_otherpartyid_fkey
        FOREIGN KEY (otherpartyid) REFERENCES public.party (partyid)
        ON UPDATE RESTRICT ON DELETE CASCADE
);

-- A note of each merge. partyid is the record that stayed. The other one is gone,
-- so only its number and name are kept. createdby is the admin.
CREATE TABLE public.party_merge (
    mergeid         integer GENERATED ALWAYS AS IDENTITY,
    partyid         integer NOT NULL,
    mergedpartyid   integer NOT NULL,
    mergedname      character varying,
    createddate     timestamp with time zone DEFAULT now(),
    createdby       uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby   uuid,
    CONSTRAINT party_merge_pkey PRIMARY KEY (mergeid),
    CONSTRAINT party_merge_partyid_fkey
        FOREIGN KEY (partyid) REFERENCES public.party (partyid)
        ON UPDATE RESTRICT ON DELETE CASCADE
);

-- A login that an admin wants to decide about later, because the person may be in
-- the church already. The row is deleted when the login is created or dropped.
CREATE TABLE public.userapp_request (
    requestid       integer GENERATED ALWAYS AS IDENTITY,
    tenantid        uuid NOT NULL,
    username        text NOT NULL,
    firstname       text NOT NULL,
    lastname        text NOT NULL,
    mobile          text,
    createddate     timestamp with time zone DEFAULT now(),
    createdby       uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby   uuid,
    CONSTRAINT userapp_request_pkey PRIMARY KEY (requestid),
    CONSTRAINT userapp_request_tenantid_username_key UNIQUE (tenantid, username),
    CONSTRAINT userapp_request_tenantid_fkey
        FOREIGN KEY (tenantid) REFERENCES public.tenant (tenantid)
        ON UPDATE RESTRICT ON DELETE CASCADE
);

-- Same protection as every other table: only the backend can read them.
ALTER TABLE public.party_notduplicate ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.party_merge ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.userapp_request ENABLE ROW LEVEL SECURITY;

COMMIT;
