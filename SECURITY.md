# Security policy

The project maintains the current `main` branch. Include the commit or package version when reporting an issue. No separate support schedule is promised for older builds.

## Reporting a concern

[Report a vulnerability privately on GitHub](https://github.com/Echo-Scorpion/picking-and-manufacturing/security/advisories/new). See [GitHub's private reporting guide](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately).

If the form is unavailable, ask a maintainer for a private reporting channel. An issue titled **Request for a private security contact** with no technical details is sufficient. Wait for the private channel before sharing the report. Keep sensitive material out of issues, pull requests, discussions, logs and screenshots.

In private, describe the affected component and version, environment, impact, expected behavior and a minimal reproduction with fictional data. Do not send credentials or real production records. Maintainers should acknowledge the report privately, agree on a disclosure timeline with the reporter, and verify a fix with a regression test before disclosing details.

## Intended use

The planner serves a single trusted local user over loopback. Do not expose it through a proxy, shared network or public web service. Use trustworthy inputs. Stop the local server with Ctrl+C after the session.

Exports can include scenarios, quantities and schedules. Keep them outside version control. The evidence review checks consistency within a supplied snapshot. Its caller must establish the source's authenticity. A simulation or accepted report cannot authorize a stock movement, machine start or warehouse change.
