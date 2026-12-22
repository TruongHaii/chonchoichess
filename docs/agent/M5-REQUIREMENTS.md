# Milestone 5: requirements and evidence

The public site on the owner's Mac, as planned in `M5-PLAN.md` and set up as in `docs/public-site.md`. Run everything
with `sh scripts/verify-milestone 5`: every check of milestones 1 to 4 and `tests/live/public.py`, the public copy as
its own process with real Chess.com games and the real Stockfish, used by two visitors under the public name. The
tunnel and the domain are checked by hand once the owner has them, and reported apart.

| Requirement | Evidence |
|---|---|
| Only the public name and this computer are answered; other names and other websites' forms are refused; the owner's site still refuses the public name (M5-MODE) | `test_public.py::test_only_the_public_name_and_this_computer_are_answered`, `…::test_the_owners_site_still_refuses_the_public_name`, `tests/live/public.py` |
| A private, random, HttpOnly, Secure, SameSite cookie per browser; the database keeps only its hash; HTTPS asked for (M5-VISITOR) | `test_public.py::test_each_browser_gets_a_private_cookie`, `tests/live/public.py` |
| PGN imports, bookmarks and practice belong to one browser; nobody reads, changes or deletes another's; the same PGN can be kept by two visitors (M5-VISITOR) | `test_public.py::test_visitors_never_see_or_change_each_others_data`, `…::test_two_visitors_who_import_the_same_pgn_each_keep_it`, `tests/live/public.py` |
| Public games and reviews are shared and reused (M5-VISITOR) | `test_public.py::test_reviews_are_shared_but_only_quick_and_standard_without_a_forced_rerun`, `tests/live/public.py` |
| No deleting a player or a review, no resource page, no full export, no AI guide (M5-SAFE, M5-AI) | `test_public.py::test_the_owners_actions_do_not_exist_on_the_public_site` (11 routes), `public.test.tsx` (hidden on the page), `tests/live/public.py` |
| Quick and standard only, no forced rerun, one review at a time per visitor, only its visitor cancels it (M5-LIMITS) | `test_public.py::test_one_review_at_a_time_per_visitor_and_only_its_owner_cancels_it`, `tests/live/public.py` |
| Limits per visitor and per address with the time to wait; dropping the cookie does not escape them; Cloudflare's address believed only through the tunnel (M5-LIMITS) | `test_public.py::test_downloads_are_limited_per_visitor_with_a_time_to_wait`, `…::test_one_address_cannot_escape_the_limit_by_dropping_its_cookie`, `…::test_the_visitor_address_comes_from_cloudflare_only_through_this_computer`, `public.test.tsx` (message) |
| Stockfish gets part of the Mac: two threads, a short queue, 15 minutes at most per review (M5-LIMITS) | `scripts/public` defaults, `docs/public-site.md` |
| Visitor data forgotten 30 days after the last visit, and PGN games nobody keeps (M5-PRIVACY) | `test_public.py::test_visitor_data_is_forgotten_after_thirty_days_without_a_visit` |
| Privacy page in Vietnamese and English; logs keep no IP addresses or player names (M5-PRIVACY) | `public.test.tsx`, `app/__main__.py` (no access log), request log by route pattern |
| Migration 0005 keeps the owner's practice as "local" and matches the models | `test_storage.py::test_practice_of_the_owner_survives_the_visitor_migration`, `…::test_fresh_database_matches_the_models` |
| Start, start at login, switch off at once, status (M5-OPS) | `scripts/public`, run by hand on 2026-12-15 (health, privacy page, refusals) |
| The owner's site keeps every feature | every earlier test, `public.test.tsx::keeps every feature on the owner site` |
