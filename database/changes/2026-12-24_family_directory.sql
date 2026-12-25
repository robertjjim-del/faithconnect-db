-- Family directory: family links, an under-18 marker, and each person's privacy choices.
--
-- Applied to the live database on 2026-12-24. Do not run it again.
-- To undo it, run 2026-12-24_family_directory_undo.sql.
--
-- Everything runs in one transaction, so an error leaves the database unchanged.
-- It adds two lookup rows, one column and one table. No existing record is changed.

BEGIN;

-- 1. Family links, for use in partyrelationship.
--    They read from child_party to parent_party, like "Branch Of":
--      Anita  (child_party) is Wife Of  Joseph (parent_party)
--      Maria  (child_party) is Child Of Joseph (parent_party)
--    Add one "Child Of" row for each parent.
INSERT INTO public.ref_relationshiptype (relationshiptypeid, relationshiptypename) VALUES
    (19, 'Wife Of'),
    (20, 'Child Of');

-- 2. Under-18 marker. Empty means not known, and the app must not list that person.
--    Churches and other organisations leave it empty.
ALTER TABLE public.party ADD COLUMN isunder18 boolean;

-- 3. What each person agreed to show. No row means not listed.
CREATE TABLE public.party_directorychoice (
    partyid           integer PRIMARY KEY,
    -- The name members see. Required for a child, as the first name only.
    -- Empty for an adult means the app shows party.partyname.
    directoryname     character varying,
    islisted          boolean NOT NULL DEFAULT false,
    showmobile        boolean NOT NULL DEFAULT false,
    showemail         boolean NOT NULL DEFAULT false,
    showaddress       boolean NOT NULL DEFAULT false,
    -- Who agreed: the person, or a parent for a child.
    agreedby_partyid  integer,
    agreeddate        date,
    howagreed         character varying,
    -- The login that saved the choice: the person's own, or an admin's.
    recordedby_userid uuid,
    updateddate       timestamp with time zone NOT NULL DEFAULT now(),
    CONSTRAINT party_directorychoice_partyid_fkey
        FOREIGN KEY (partyid) REFERENCES public.party (partyid)
        ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT party_directorychoice_agreedby_partyid_fkey
        FOREIGN KEY (agreedby_partyid) REFERENCES public.party (partyid)
        ON UPDATE RESTRICT ON DELETE RESTRICT,
    CONSTRAINT party_directorychoice_recordedby_userid_fkey
        FOREIGN KEY (recordedby_userid) REFERENCES public.userapp (userid)
        ON UPDATE RESTRICT ON DELETE SET NULL,
    -- Nobody can be listed without a record of who agreed and when.
    CONSTRAINT party_directorychoice_agreement_check
        CHECK (NOT islisted OR (agreedby_partyid IS NOT NULL AND agreeddate IS NOT NULL))
);

-- Same protection as every other table: only the backend can read it.
ALTER TABLE public.party_directorychoice ENABLE ROW LEVEL SECURITY;

COMMIT;
