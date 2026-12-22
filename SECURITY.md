# Security
Report vulnerabilities privately (GitHub "Report a vulnerability"), not in public issues.

## Protections
- Outbound page requests: public addresses only, checked again at connect time and on every redirect; 8 MB decompressed cap.
- Browser rendering: sandboxed browser with no direct network; every request is served by the guarded client. In containers without sandbox support, rendering fails instead of running unsandboxed.
- HTML and PDF parsing run in a separate process that is killed after 30 seconds (no hard memory limit on Windows).
- API: Host check, custom-header CSRF check, no CORS; optional password with lockout and expiring sessions.
- Keys: DPAPI (Windows) or a Fernet key file (other systems; protect `data/`).
- Scraped text is untrusted: the AI has no tools and its quotes are checked against the source.
- Exports neutralize spreadsheet formulas and escape HTML.

## Behind a reverse proxy
Set `FORWARDED_ALLOW_IPS` to the proxy's address so login limits apply to real clients. Without it everyone shares the proxy's address. Never use `*` if the app port is reachable directly.

## Login limits
Failed logins are limited per client. A very large attack from thousands of addresses can delay sign-in for other network clients; signing in on the computer itself is counted separately.

## Not covered
Multi-user permissions, built-in HTTPS, encryption of research data at rest, malware scanning of uploads. SearXNG, Ollama and AI base URLs that you configure may be private addresses by design.
