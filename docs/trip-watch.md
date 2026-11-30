# Fares trip watches, separate from the route sweep

Private Spine page: /fares/watches. A signed-in user enters two three-letter airport/city codes, exact dates and a premium cabin. A fixed one-adult USD return query can report the best observed nonstop and one-stop fare, each as a starting price only. Results include a timestamp, failure state and history. Watches can pause, resume, or be removed.

The existing route sweep and quote desk are unchanged. No email, alerts outside the app, booking or passenger identity are involved. There is no evidence of scheduled collection until an actual configured worker has run. The user page distinguishes an unconfigured installation, no attempt yet, a failed check, an empty result, an unmatched premium option, and an old check. It also retains the previous good observations in history.

## Wiring and verification before a real release
- Deploy both halves together in approved environments. The existing `bin/daily-loop` publishes the regular report before attempting watches, under the existing `capture.lock`. The watch pass is opt-in and a failure does not suppress the regular report. Inspect the running checkout, lock and timer path before installation; confirm whether the existing loop needs one controlled restart to load the change.
- Provision a fresh dedicated 32-byte hex token to the Spine setting `FARES_WATCH_KEY` and to the collector as either that environment variable or `trip-watch.key` in its existing private FARES_DATA directory (owned by the collector user, mode 0600). Spine's private-network listener also verifies the remote network prefix. Do not use or spread the main Spine token. Worker refuses redirects and disables proxies. No key provisioning, timer install or real search is part of an offline implementation.
- Verify one approved test watch enters through the signed-in browser, survives reload, is collected once by the timer (source lookup and result return), shows timestamp and price or accurate failure in the app, and becomes quiet on pause/delete. Verify with no keys shown. Check regular sweep separately. Then remove the test watch. Roll back by disabling the watch worker before restoring the earlier Spine version; don't delete user data.
- Each run requests at most 10 due watches, alternating oldest/unchecked first. It stops after an upstream refusal/error without trying another network route or bypass. A stale result after pause/version change is rejected. App stores the latest 60 attempts per watch.

## Flexible dates (candidate)
The new form accepts an inclusive outbound departure window (at most 62
calendar dates) and an inclusive range of destination nights (1–60). The
return date is searched, not set by a second window. Destination nights are
the difference between the outbound final segment's local arrival date and
the requested local return departure date. Result rows cannot prove return
flight, stops or cabin. Missing or malformed arrival dates cannot pass a
stay constraint. Exact watches keep their original behavior and payload.

The existing private GET /due returns legacy exact jobs only. The collector
requests /due?flex=1 after a successful exact pass and only processes a
response with the explicit contract marker. It checks at most three pairs
per flexible watch and nine flexible pairs per run, spreads early checks
across dates and possible lengths, then prioritizes untested pairs. Search
bounds consider destination arrival offsets from one day earlier to three
days later. No claim of exhaustive coverage; the UI shows precisely which
pairs were attempted. A vendor failure stops further queries in that run.
Existing keys, protection, cadence and routing remain in place. No new
paid integration, message, trip search at setup, or booking.

Before any rollout: verify independent builds, private credential behavior
and a live synthetic flexible fixture within approved scope, then remove the
fixture. Stage Spine and collector together; old exact collector can coexist
but will not populate flexible checks. Flexible watches use a separate record type so a rollback ignores rather
than sends them to the legacy collector. Rollback hides and stops checking
flexible watches until restored; it does not delete their records. Verify
this behavior and that exact watches continue uninterrupted. Tests use local fake source data and the real app-to-collector
protocol; the external response on the deployed collector is not verified
by those tests.
