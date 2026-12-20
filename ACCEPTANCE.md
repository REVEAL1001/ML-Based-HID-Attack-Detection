# Candidate acceptance

## Data handling

Keep the installation outside shared and cloud-synced folders. A desktop managed by OneDrive may sync ProjectData independently of the application. The application inherits NTFS permissions and has no analyst login, database encryption or automatic purge. Restrict the entire folder to the authorized account and administrators. Protect backups, logs and CSV exports under the same policy as the original records. Review the retention period before each pilot. The agent's --retention-report DAYS is informational.

The Windows collector uses transient key identities in memory to pair events. Timing summaries, session tokens, interface fingerprints, associations, scores, control actions and review notes can remain on disk. The PnP inventory is queried even while stopped. The agent gates event writes while paused or stopped. Stable hashed interface identifiers are linkable. Polling can miss short connections. Session sources and interfaces are not counts of physical keyboards. Device mappings may remain incomplete after removal.

The standalone model is trusted only for the pinned digest. [Joblib's documentation](https://joblib.readthedocs.io/en/latest/generated/joblib.load.html) explains the code execution risk when loading untrusted files. Keep the executable and bundled modules protected too. Never replace the model with a downloaded artifact to resolve an integrity failure.

For upgrades, exit first, back up the entire previous installation and extract the candidate alongside it. Preserve config/monitoring_allowlist.json under ProjectData after validating it. Copy only approved historical and operational records while all writers are stopped. Keep SQLite companion files with their databases. Retain the new candidate model and executables. Recheck monitoring scope before starting. Roll back by reopening the previous installation after the candidate exits.

## One manual acceptance run

On a clean Windows account without development Python, use only benign test text, an approved keyboard and an authorized test machine.

1. Extract locally. Launch twice. Expect one employee console, a visible tray, stopped monitoring and no secondary input window. Close with X, then restore via the tray.
2. Check the restrictive default. Start, enter harmless test text in Notepad, switch to an excluded app and return. Check that incomplete windows do not span apps. Pause, resume, and confirm that paused activity adds no windows.
3. Connect and remove a test keyboard during an active session, waiting several polling cycles at each step. Stop and save. Confirm the SOC shows actual observation times and pseudonyms. Verify unmatched observations remain separate from timing alerts.
4. Test single and bulk review with authorized fixtures. Confirm counts, preserved notes, filtered exports and refresh persistence. A timing flag is never an automatic verdict.
5. Change the scope and confirm monitoring stays off after restart. Exercise tray restore and explicit exit. Confirm owned processes exit and another local service is never opened or terminated. Restart and verify saved settings and history.
6. Repeat on a second clean machine and record OS, build checksum, observed failures and results before deciding whether to publish.

## Research limits

The KeyRecs human and synthetic holdout produced [[3725, 40], [32, 328]], about 98.3% accuracy, 91.11% synthetic recall, 1.06% human false positives and F1 0.901. The rule baseline reported 94.42% accuracy, 68.47% precision, 66.94% recall and F1 0.677. Isolation Forest reported 0% HID detection and 3.82% human false positives. The separate physical pilot had 44/44 human and 12/12 emulated windows classified correctly. Earlier unseen synthetic strategies yielded near-zero detection. These experiments do not establish production readiness or intent. The model uses 11 timing features. USB observations provide context only.
