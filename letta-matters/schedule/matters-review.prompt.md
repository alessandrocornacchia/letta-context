[scheduled matters review]
Link recent coding work to the matters you already track. Follow reference/matters.md; read it first.

This review is glue only: it never creates matters, never changes a matter's status, and never reads email, Slack or other sources to look for new matters. Matters and their status come from Alessandro or an external input.

1. Find when the last review ran in matters/_reviews.md (if missing, look back 14 days). If there are no active matters in matters/, just log the run and stop.

2. Run `paseo ls -a -g --json` (all sessions, **including archived ones**) and `paseo workspace ls --json` (extra detail on active workspaces only; it does not list archived ones).
   - Work is often finished and archived between two reviews, so start from the sessions list: include sessions created, changed or archived since the last review, whether or not their workspace is still active. Being archived is itself a change to record.
   - For each, find the existing matter it clearly belongs to (join on repository + branch, identifying the repository by its remote or, if Paseo only shows a path, by its name, never by the full path, which differs between machines; also the matter's sources, such as PR links) and add or update the attempt, marked "observed". For an archived session, take branch and folder from the session's own record (or `paseo inspect <agent>`): its worktree may be gone.
   - Ignore sessions that match no matter. Don't read session histories.
   - If the paseo command fails, note it in the review line and stop.

3. Append one line to matters/_reviews.md: date and time, attempts added or updated (per matter), and any problem. Keep the last 10 lines.

Don't message Alessandro unless you can't tell which of two matters a session belongs to and it matters for his work.
