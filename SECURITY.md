# Security Policy

Reel to MD is designed for one trusted user on a private LAN. It does not include authentication, authorization, accounts, or tenant isolation.

Do not expose it directly to the public internet. Use TLS and authentication at a reverse proxy, VPN, or access gateway. Anyone who can reach the application can submit jobs, view job history and generated notes, and replace provider credentials or Instagram cookies.

Report suspected vulnerabilities privately to the repository owner rather than opening a public issue containing credentials, cookies, private Reel URLs, or logs.
