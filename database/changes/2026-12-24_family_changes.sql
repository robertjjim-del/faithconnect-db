-- Family changes: what a member asked to change about someone in their family,
-- or to remove, until an admin approves it.
--
-- Applied to the live database on 2026-12-24. Do not run it again.
-- To undo it, run 2026-12-24_family_changes_undo.sql.
--
-- Everything runs in one transaction, so an error leaves the database unchanged.
-- It adds one empty table. No existing table or record is changed.

BEGIN;

-- One open request for each person. The row is deleted once an admin decides.
CREATE TABLE public.party_changerequest (
    partyid         integer PRIMARY KEY,
    -- True: take this person out of the family. False: change their details.
    isremoval       boolean NOT NULL,
    -- The new details, as the member entered them. Empty for a removal.
    details         jsonb,
    -- createdby is the login of the member who asked.
    createddate     timestamp with time zone DEFAULT now(),
    createdby       uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby   uuid,
    CONSTRAINT party_changerequest_partyid_fkey
        FOREIGN KEY (partyid) REFERENCES public.party (partyid)
        ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT party_changerequest_details_check
        CHECK (isremoval = (details IS NULL))
);

-- Same protection as every other table: only the backend can read it.
ALTER TABLE public.party_changerequest ENABLE ROW LEVEL SECURITY;

COMMIT;
