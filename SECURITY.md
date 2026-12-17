# Security

## Firmware dumps

Firmware dumps often contain cloud credentials, WiFi passwords, device keys and tokens.

- The tool only writes an allow-listed, shareable set of fields to its report.
- The CI workflow downloads the attachment into an ephemeral runner, analyzes it, and deletes it afterwards.
- The attachment itself remains in the GitHub issue. Do not upload a dump if you do not want it stored there.
- Never publish a raw dump in a repository or release asset.

## Processing untrusted firmware

The CI treats every attached file as untrusted input:

- only GitHub issue-attachment URLs are accepted;
- downloads are capped at 32 MiB, zip extraction at 64 MiB / 32 members;
- zip path traversal is rejected;
- the firmware is parsed, never executed;
- the job has a 10 minute timeout and only `contents: read` + `issues: write` permissions.

## Reporting a vulnerability

Please report parser crashes, denial-of-service inputs, or token leaks privately via GitHub Security Advisories:

https://github.com/kelvinzer0/cozylife2obk/security/advisories/new

Do not open a public issue for a vulnerability before it is fixed.
