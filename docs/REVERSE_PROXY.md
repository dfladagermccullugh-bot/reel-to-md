# Reverse Proxies

Root and prefixed examples are in `deploy/Caddyfile` and `deploy/nginx.conf`.

For root hosting, set `PUBLIC_BASE_URL` to the external origin. For prefixed hosting, set both `PUBLIC_BASE_URL=https://host.example/reelmd` and `ROOT_PATH=/reelmd`, and configure the proxy to strip `/reelmd` before forwarding.

Set `TRUSTED_PROXY_IPS` to a comma-separated list of actual proxy addresses. Do not use `*` unless only a tightly controlled container network can reach the application.

Reel to MD provides no authentication or TLS. Internet exposure requires Caddy authentication or `forward_auth`, nginx basic auth or an authentication proxy, Authelia, Authentik, Tailscale, or equivalent access control.
