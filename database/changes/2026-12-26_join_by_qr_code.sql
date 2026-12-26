-- Register by QR code: each church's code, and what people entered when they used it.
--
-- Applied to the live database on 2026-12-26.
-- Run it after 2026-12-26_decline_and_volunteer.sql, and before the app that needs it.
-- To undo it, run 2026-12-26_join_by_qr_code_undo.sql.
--
-- Everything runs in one transaction, so an error leaves the database unchanged.
-- It adds two columns to tenant and two to userapp_request. No table is added, and no
-- existing record changes. Every church starts with its code turned off.

BEGIN;

ALTER TABLE public.tenant
    -- The end of the web address in the QR code. Empty until an admin turns it on.
    ADD COLUMN joincode text,
    -- Whether people can register with the code now.
    ADD COLUMN joinopen boolean NOT NULL DEFAULT false,
    ADD CONSTRAINT tenant_joincode_key UNIQUE (joincode),
    ADD CONSTRAINT tenant_joinopen_check CHECK (NOT joinopen OR joincode IS NOT NULL);

-- Both are empty for a login that an admin entered and wants to decide about later.
ALTER TABLE public.userapp_request
    -- The password the person chose, hashed as in userapp.
    ADD COLUMN password text,
    -- Whether they entered the code that was sent to their email address.
    ADD COLUMN emailconfirmed boolean,
    ADD CONSTRAINT userapp_request_signup_check CHECK (
        (password IS NULL) = (emailconfirmed IS NULL)
    );

COMMIT;
