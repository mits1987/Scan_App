# Scan App

Shop-floor scanning application for Kreativ Gravures - camera-based Sales Order barcode scanning with workflow transitions.

## Overview

Progressive Web App (PWA) for shop-floor workers to scan Sales Order barcodes and transition workflow states using mobile device cameras.

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                      Scan App Architecture                   │
├─────────────────────────────────────────────────────────────┤
│  Frontend: scan.html (SPA, vanilla JS)                      │
│  Camera: navigator.mediaDevices.getUserMedia()              │
│  Barcode: BarcodeDetector API + fallback                    │
│  PWA: Service Worker (scan-sw.js) + Manifest               │
│  Auth: Session-based (CSRF token via session_info)         │
│  API: /api/method/scan_app.api.apply_status                │
└─────────────────────────────────────────────────────────────┘
```

## URLs

| Environment | URL | Notes |
|-------------|-----|-------|
| **Production** | `https://129.213.144.194/scan` | Serves kreativ216 on :443 |
| **Legacy (broken)** | `http://129.213.144.194:86/scan` | Redirects to HTTPS |
| **Sandbox** | `https://krunal.kreativgravures.com/scan` | Cloudflare → :88 |

## Key Requirements

- **HTTPS Required** - Camera/PWA needs secure context
- **HTTPS on IP** - Let's Encrypt IP certificate (shortlived profile, 160h)
- **Camera Permission** - Must grant on first visit
- **HTTPS on IP** - Let's Encrypt shortlived profile (160h validity)

## TLS Certificate (IP Address)

| Property | Value |
|----------|-------|
| **Type** | Let's Encrypt IP-address certificate |
| **Profile** | `shortlived` (only profile supporting IP identifiers) |
| **Validity** | 160h (~6.7 days) |
| **Cert** | `/etc/letsencrypt/live/129.213.144.194/fullchain.pem` |
| **Key** | `/etc/letsencrypt/live/129.213.144.194/privkey.pem` |
| **Chain** | YE2 → Root YE → ISRG Root X2 → ISRG Root X1 |

## Nginx Configuration

| File | Purpose |
|------|---------|
| `/etc/nginx/conf.d/scan-ip-acme.conf` | Port 80: ACME HTTP-01 challenge + HTTPS redirect |
| `/etc/nginx/conf.d/scan-ip-tls.conf` | Port 443 (kreativ216) + Port 88 redirect (krunal_test) |
| `/etc/nginx/conf.d/frappe-bench-v16.conf` | Main config (ports 85, 86, 88) |

### Critical Nginx Gotchas

1. **conf.d order matters**: `frappe-bench-v16.conf` sorts BEFORE `scan-ip-*.conf` → keeps :86/:88 defaults for Cloudflare
2. **Global SSL config is broken**: `/etc/nginx/nginx.conf` has `ssl_protocols SSLv3 TLSv1` + RC4 → **MUST override in :443 block**
3. **conf.d alphabetical order** determines default server for ports 86/88/443

## Certbot (IP Certificate)

```bash
# Staging test first
sudo certbot certonly --staging --preferred-profile shortlived \
  --webroot --webroot-path /var/www/certbot \
  --ip-address 129.213.144.194 \
  --email admin@kreativ.com --agree-tos --non-interactive

# Production
sudo certbot certonly --preferred-profile shortlived \
  --webroot --webroot-path /var/www/certbot \
  --ip-address 129.213.144.194 \
  --email admin@kreativ.com --agree-tos --non-interactive

# Force renew
sudo certbot renew --force-renewal --cert-name 129.213.144.194
```

### Renewal

- **Timer**: snap certbot timer (twice daily at half-life ~80h)
- **Watchdog**: `/usr/local/sbin/scan-ip-cert-watchdog.sh` (every 6h via systemd)
- **Only force-renews** inside 24h of expiry (last resort)

## Cloudflare Topology

```
Cloudflare Edge (TLS termination)
    ↓ plaintext HTTP on :88
Origin (Host: krunal.kreativgravures.com)
    ↓ plaintext HTTP on :86
Production Origin (Host: 162.kreativgravures.com)
```

- CF terminates TLS at edge
- Plaintext HTTP on :88 to origin (Host: `krunal.kreativgravures.com`)
- Origin TLS on :443 is additive, independent of CF
- CF IPs: `104.21.31.86`, `172.67.175.129`

## Assets

| File | Purpose |
|------|---------|
| `scan.html` | Main SPA entry point |
| `scan-sw.js` | Service Worker (network-first page, cache-first assets) |
| `scan-manifest.json` | PWA Manifest |
| `scan-icon-192.png` | PWA Icon (192x192) |
| `scan-icon-512.png` | PWA Icon (512x512) |

## API Endpoints

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/api/method/scan_app.api.apply_status` | POST | Apply workflow transition |
| `/api/method/scan_app.session.session_info` | GET | Get CSRF token + user info |
| `/api/method/scan_app.api.get_workflow_actions` | GET | Get available actions for SO |

## Service Worker

- **Scope**: `/scan`
- **Strategy**: Network-first for page, cache-first for assets
- **Registration**: Auto on `/scan` page load
- **Issue**: Service workers don't install in server's snap Chromium (local browser artifact)

## Development

```bash
# Build assets (if JS/CSS changed)
bench --site <site> build-assets

# Clear cache after changes
bench --site <site> clear-cache
```

## Troubleshooting

| Issue | Solution |
|-------|----------|
| No camera access | Use HTTPS URL (`https://129.213.144.194/scan`), not HTTP |
| PWA not installing | Needs HTTPS + manifest + SW; test on real Android |
| Camera permission denied | Check browser permissions; clear site data |
| Certificate expired | Run `sudo certbot renew --force-renewal --cert-name 129.213.144.194` |
| Redirect loop | Check nginx conf.d order; ensure :86/:88 defaults for CF |

## Deployment Checklist

- [ ] TLS cert valid (check `openssl x509 -in /etc/letsencrypt/live/129.213.144.194/cert.pem -noout -dates`)
- [ ] Nginx config valid (`nginx -t`)
- [ ] Port 443 accessible externally
- [ ] Port 80 accessible for ACME
- [ ] Scan App assets served correctly
- [ ] Service worker registers
- [ ] Camera permission prompts on Android
- [ ] PWA install prompt appears

---

*Last updated: 2026-12-16*