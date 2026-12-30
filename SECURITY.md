# Security policy

Report a vulnerability privately through GitHub: the "Security" tab of this repository, then "Report a
vulnerability". Please include the commit hash, the command or input that shows the problem and what you expected.
Do not open a public issue for a vulnerability.

This is open source maintained by one person, not a commercial service: reports are answered and fixed as soon as
possible, with no fixed deadline. A fix is published as a new commit with the report described in its message, and
credited to the reporter if they wish.

Scope: the code and the data files of this repository. Out of scope: the services it reads (EUR-Lex, Normattiva,
TRACES, the Federal Register, prefecture websites, ANAC/Open Contracting data, the JRC map, W3C, GS1,
time-stamp authorities and OpenTimestamps calendars); report problems in those to their owners.

Cryptographic weaknesses are in scope: an algorithm that should not be accepted, a signature, proof or time-stamp
that verifies when it should not, or data sent without TLS.
