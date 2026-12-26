-- Undo 2026-12-26_join_by_qr_code.sql.
--
-- It stops if anyone who registered with a QR code still waits for an admin, because
-- undoing it would lose their password. The churches' codes are deleted. Everything runs
-- in one transaction, so an error leaves the database unchanged.

BEGIN;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM public.userapp_request WHERE password IS NOT NULL) THEN
        RAISE EXCEPTION 'People are waiting under New sign-ups. Approve or decline them first. Nothing was changed.';
    END IF;
END $$;

ALTER TABLE public.userapp_request
    DROP CONSTRAINT userapp_request_signup_check,
    DROP COLUMN emailconfirmed,
    DROP COLUMN password;

ALTER TABLE public.tenant
    DROP CONSTRAINT tenant_joinopen_check,
    DROP CONSTRAINT tenant_joincode_key,
    DROP COLUMN joinopen,
    DROP COLUMN joincode;

COMMIT;
