-- Sharing jobs: two adults in a family see each other's jobs once both agree.
--
-- Not applied to the live database yet. Run it before the app that needs it goes live.
-- To undo it, run 2026-12-26_share_jobs_undo.sql.
--
-- It adds two empty columns to the family links. No existing record changes.

BEGIN;

-- What each end of the link answered: true for yes, false for no, empty if not asked yet.
-- They are used only between two adults who each have a login. For a husband and wife
-- ("Wife Of") they stay empty, because those two always see each other's jobs.
ALTER TABLE public.partyrelationship
    ADD COLUMN isparentsharing boolean,
    ADD COLUMN ischildsharing boolean;

COMMIT;
