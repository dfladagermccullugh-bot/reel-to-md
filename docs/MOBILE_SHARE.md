# Mobile Sharing

## Android

Open Reel to MD in Chrome while connected to the trusted LAN, install the PWA, then share an Instagram Reel URL or Instagram share text to "Reel to MD." The PWA posts the share payload to `/share`, which extracts exactly one Reel URL and opens its job status.

## Apple Shortcut

1. Create a new Shortcut and enable it in the Share Sheet for URLs.
2. Add **Get Contents of URL**.
3. Use `https://YOUR-REELMD-HOST/api/v1/jobs`, method `POST`, request body `JSON`.
4. Add the `url` text field and set its value to **Shortcut Input**.
5. Add **Get Dictionary Value** for `status_url`.
6. Add **Open URLs** using that value.

The exact endpoint for the current installation is also displayed on the setup page. Sharing works only when the phone can reach the LAN service or an authenticated reverse proxy/VPN endpoint.
