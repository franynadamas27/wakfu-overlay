# Security

## Report a problem

Use [private vulnerability reporting](https://github.com/franynadamas27/wakfu-overlay/security/advisories/new)
if it is enabled in the repository. Otherwise open an issue without the details and ask for a
private contact. Only the latest version is maintained.

## What the application does with your data

- Reads one log file, read-only. Chat lines are dropped and never stored.
- Stores fights, which include character names, in `%LOCALAPPDATA%\WakfuCombatInsights`.
- Makes no network connections. A local named pipe only prevents a second instance.
- Registers two global shortcuts. It does not record keys.
- Writes to the registry only if you turn on "Start with Windows".

Files you import are parsed as data and validated. Use "Hide player names" before sharing an export.

Builds are not signed. Download them only from this repository and compare the SHA-256.
