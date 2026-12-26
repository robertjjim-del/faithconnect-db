-- Undo 2026-12-26_countries.sql.
--
-- It keeps the United Kingdom, India and every country that a town in city_lookup or a region in
-- state_lookup belongs to, so no address is lost.

BEGIN;

DELETE FROM public.country_lookup c
WHERE c.countrycode NOT IN ('UK', 'IN')
  AND NOT EXISTS (SELECT 1 FROM public.city_lookup t WHERE t.countrycode = c.countrycode)
  AND NOT EXISTS (SELECT 1 FROM public.state_lookup s WHERE s.countrycode = c.countrycode);

COMMIT;
