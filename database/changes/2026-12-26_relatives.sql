-- Relatives: a father, mother, brother, sister or other relative in "My family".
--
-- Applied to the live database on 2026-12-26. Do not run it again.
-- To undo it, run 2026-12-26_relatives_undo.sql.
--
-- Everything runs in one transaction, so an error leaves the database unchanged.
-- It adds five kinds of family link and one empty column. No existing record changes.

BEGIN;

-- 1. The links read from child_party to parent_party, like "Wife Of":
--      Thomas (child_party) is Father Of Joseph (parent_party)
--    They go one way. Joseph has Thomas in "My family", because Joseph added him.
INSERT INTO public.ref_relationshiptype (relationshiptypeid, relationshiptypename) VALUES
    (21, 'Father Of'),
    (22, 'Mother Of'),
    (23, 'Brother Of'),
    (24, 'Sister Of'),
    (25, 'Relative Of');

-- 2. What a "Relative Of" is, such as "Grandmother". Empty for every other link.
ALTER TABLE public.partyrelationship ADD COLUMN relationname character varying(40);

COMMIT;
