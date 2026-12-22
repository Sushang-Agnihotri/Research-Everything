# Development log
## 2026-12-22
- Checked repositories and licenses; chose a small dependency set (ARCHITECTURE.md).
- Built backend, UI and Windows scripts; 21 tests.
- Live runs led to fixes: DuckDuckGo default region, ad links, directory sites listed as companies, SEO page titles as names.
- Port moved from 8765 (already in use) to 8790.
- Automated security review: 7 findings fixed (DNS rebinding, browser redirects, UNC paths, login guessing, allowlist redirect, compression bomb, Docker without password). 27 tests.
- Second review: 3 findings fixed (lockout per client, rendered-page URL attribution, download size and time caps). 28 tests.
- Third review: 3 findings fixed (redirect attribution in rendered pages, global and /64 login limits, proxy setting documented). 29 tests.
- Fourth review: 3 findings fixed (login limit could fail open when its table filled, IPv4-mapped grouping, rendered-page read race). 30 tests.
- Fifth review: 2 findings fixed (origin now read from the browser, fixed hash buckets for login limits with a separate counter for this computer). 30 tests.
- Sixth review: 5 findings fixed (strict Host parsing, IPv6 transition addresses, saved key bound to its server, browser sandbox, parser process limits). 40 tests.
- Seventh review: 6 fixes (saved-key binding, Markdown export escaping, slow pattern, render deadline, source delimiters, contact-page hosts). 43 tests.
- Eighth review: Markdown escaping now covers backslashes and all line breaks. 44 tests.
- Published on GitHub; added clean-machine install and Docker checks. Owner-only file permissions on Linux/macOS and a verified PID file for stop. 45 tests.
