-- Give ordinary members a real role instead of an empty one.
-- Applied to the live database on 2026-12-23. Safe to run again.
BEGIN;

INSERT INTO public.ref_role (roleid, rolename)
SELECT (SELECT max(roleid) + 1 FROM public.ref_role), 'Member'
WHERE NOT EXISTS (SELECT 1 FROM public.ref_role WHERE rolename = 'Member');

UPDATE public.user_tenants
SET role_id = (SELECT roleid FROM public.ref_role WHERE rolename = 'Member')
WHERE role_id IS NULL;

COMMIT;
