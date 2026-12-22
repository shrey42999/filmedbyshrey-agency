# Modeling & talent agency platform

## Production server: filmedbyshrey.in

The production deployment uses host Nginx with a Let's Encrypt certificate.
`docker-compose.override.yml` disables Caddy and exposes the application gateway
only at `127.0.0.1:8080`. Host Nginx forwards requests to that gateway, which
routes frontend, API, staff, and public media requests. Its forwarded protocol
header must come from the trusted host proxy. Private media is never served.

On the server, use `/opt/agency` and ordinary `sudo docker compose` commands;
Compose loads the override automatically. To update uploaded code:

```bash
cd /opt/agency
sudo /usr/local/bin/agency-backup
sudo docker compose --parallel 1 build
sudo docker compose up -d
sudo docker compose ps
```

The live host configuration is `deploy/nginx-host.conf`, installed at
`/etc/nginx/sites-available/agency`. It requires an issued certificate and
`deploy/nginx-cloudflare.conf` installed in `/etc/nginx/conf.d/`. Cloudflare stays
in Flexible mode at the owner’s request. Nginx trusts the forwarded HTTPS
protocol only from Cloudflare source networks, preventing redirect loops and
preserving secure cookie/CSRF behavior. Browser-to-Cloudflare traffic is HTTPS;
Cloudflare-to-origin traffic is HTTP in this mode. The origin also supports
HTTPS for a future switch to Full (strict). Check changes with `sudo nginx -t`
before reloading Nginx. Certificate renewal uses the
`certbot.timer` systemd timer. Daily database/media backups are stored locally in
`/opt/agency-backups`; off-server backup storage still needs configuration.

The legacy Caddy/domain instructions below describe the original deployment,
and do not apply while the production override is present.

A managed modeling and casting agency website built from the SRS (v1.0, 16 Dec 2026). It has four parts:

- **Brand-only talent directory**, with filters for work city, language, category, age, height and Instagram followers.
- **Model portal**: profile, photos, private rate, follower count, Filmed by Shrey shoot requests and bookings.
- **Brand portal**: shortlist, campaign enquiries, accepting quotes, bookings, payments and contracts.
- **Intro videos** are optional. Models need one to four photos. Photos appear automatically on live profiles. Upload one MP4 or MOV of up to 50 MB and 60 seconds under Photos & video. Staff review the private 720p copy before brands can see it. Local development and tests require FFmpeg and ffprobe. Docker includes both.
- **Gigs** at `/brand/gigs` and `/model/gigs`. Brands publish briefs, review live applicant profiles and close calls. Models browse and apply once per gig. Only models can access portfolio packages.
- **Staff portal** at `/staff/`, with email and password sign-in. It covers the review queue, profile galleries, badges, the enquiry CRM, quotes, bookings, payments, payouts, contracts, packages, settings and the audit log.

| Layer | Tech |
|---|---|
| Frontend | Next.js 15 (App Router, TypeScript, Tailwind v4) |
| Backend | Django 5.2 + Django REST Framework, custom staff workspace with server-rendered forms |
| Database | PostgreSQL 16 |
| Jobs | Celery + Redis (emails, badge expiry and reminders) |
| Web server | Caddy (routing, gzip, automatic HTTPS once a domain is set) |
| Deploy | Docker Compose on the EC2 server |

## Deploy / update

From your Mac, inside this folder:

```bash
./deploy.sh ~/path/to/filmedbyshrey.pem you@youremail.com
```

On the **first run** the script does all of the following:

- installs Docker
- adds swap if the instance is small
- generates `.env` with a random secret key and database password
- builds and starts all containers
- installs the daily backup job
- creates the **owner account** for the email you pass, and prints a temporary password **once**

Later runs only upload the code and rebuild. Your `.env`, database and photos are kept.

**Before you deploy**, the AWS security group for the instance must allow inbound:

- **22** from your IP
- **80** and **443** from anywhere

### First sign-in (owner)
1. Open `https://filmedbyshrey.in/staff/` and sign in with the owner email and temporary password.
2. Open the account menu and choose **Change password**.
3. In **Site settings & policies**, set:
   - the agency name, support email, phone and WhatsApp
   - the hero photo (rights-cleared)
   - the policies (see "Decisions still open" below)
4. Create staff accounts under **Users** (role "Customer support / casting manager"). Then add each one to a group: *Casting manager*, *Customer support*, *Finance* or *Admin*.

### Turning on a domain + HTTPS
1. Point the domain's A record at `13.201.89.150`.
2. On the server, edit `/opt/agency/.env`:
   ```
   SITE_ADDRESS=yourdomain.in, www.yourdomain.in
   DJANGO_ALLOWED_HOSTS=yourdomain.in,www.yourdomain.in,13.201.89.150,localhost,backend
   DJANGO_CSRF_TRUSTED_ORIGINS=https://yourdomain.in,https://www.yourdomain.in
   SITE_URL=https://yourdomain.in
   SECURE_COOKIES=1
   NOINDEX=0          # only when you're ready for Google to index the site
   ```
3. `cd /opt/agency && sudo docker compose up -d`. Caddy gets the certificate automatically.

### Email
Until SMTP is configured, emails are only written to the backend log: `sudo docker compose logs backend`. That includes verification, password reset and the notifications to staff, models and brands. To send real email, put your provider's details in the `EMAIL_*` values in `.env`, for example Amazon SES, Zoho or Google Workspace SMTP. Use:

```
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
```

and set `AGENCY_NOTIFY_EMAILS` to the inboxes that should get "new enquiry" alerts.

## Operations

| Task | Command (on the server, in `/opt/agency`) |
|---|---|
| Status | `sudo docker compose ps` |
| Logs | `sudo docker compose logs -f backend` (or `frontend`, `caddy`, `worker`) |
| Restart | `sudo docker compose restart` |
| Django shell | `sudo docker compose exec backend python manage.py shell` |
| Manual backup | `sudo /usr/local/bin/agency-backup` |

### Backups
`deploy/backup.sh` runs daily at 02:30 server time, from root's crontab. It writes a PostgreSQL dump plus archives of private and public media to `/opt/agency-backups` and keeps 14 days. **Copy these off the server** (for example `aws s3 sync`), because a backup that lives on the same disk doesn't protect against losing the instance.

**Restore:**
```bash
cd /opt/agency
sudo docker compose stop backend worker beat
sudo docker compose exec -T db pg_restore -U agency -d agency --clean --if-exists < /opt/agency-backups/db-YYYYMMDD-HHMM.dump
for v in media_private media_public; do sudo docker run --rm -v agency_$v:/v -v /opt/agency-backups:/in alpine sh -c "cd /v && tar xzf /in/$v-YYYYMMDD-HHMM.tgz"; done
sudo docker compose up -d
```

### Rollback
Every deploy replaces the code in `/opt/agency`. To roll back:

1. Redeploy the previous copy of this folder from your Mac with `./deploy.sh`.
2. If a database migration caused the problem, restore the database dump taken before the deploy (see Restore above).
3. Take a manual backup before risky updates.

## Local development
```bash
# backend
cd backend && pip install -r requirements.txt
export DJANGO_DEBUG=1   # uses local Postgres agency/agency@localhost
python manage.py migrate && python manage.py setup_agency && python manage.py create_owner you@example.com
python manage.py runserver
# frontend
cd frontend && npm install && npm run dev   # proxies /api, /staff, /media to :8000
```
Tests: `cd backend && DJANGO_DEBUG=1 TESTING=1 python manage.py test core.tests`. There are 19 acceptance tests covering SRS section 15:

- privacy leaks and cross-tenant isolation
- follower thresholds and work-location search
- package price snapshots and the featured flow
- quotes, bookings and payments, plus idempotency
- staff authentication and upload validation

## How privacy is enforced
- Client and guest API responses are built from explicit allow-lists (`talent/serializers.py`). Phone, email, legal name, date of birth, Instagram handle and link, rates (unless your price policy allows), notes, payouts and file keys are never included.
- Original photos and unapproved derivatives live in a private volume that the web server can't reach. Approved photos are re-encoded (EXIF/GPS stripped) and copied to the public volume under random names. They are deleted from there when a profile is hidden or suspended.
- Bios and other client-facing text are checked for phone numbers, emails, links and @handles.
- Every badge, review, status change, payment and private-data view is written to the **audit log**.
- Staff can only sign in through `/staff/`. The public login refuses staff accounts.

## Decisions still open (SRS section 16)
Everything below is configurable and nothing is hard-coded. The current defaults:

| Decision | Current default | Where to change |
|---|---|---|
| Agency name / domain | `filmedbyshrey`, `filmedbyshrey.in` | Site settings, `.env` |
| Directory access | Active brand accounts only | API permissions |
| Price visibility | "Request quotation" (no amounts shown) | Site settings |
| Display name | Model's alias | Site settings |
| Minimum age | 18 | Site settings |
| Featured eligibility | All 4 packages eligible; manual staff activation after delivery | Portfolio packages |
| Featured validity | Lifetime (blank) | Site settings or per package |
| Appearance filter | Off | Site settings |
| Commission, advance %, tax, payout schedule | Not assumed; staff enter line items per quote | Quotes |
| Terms & privacy wording | Draft summaries marked "draft" | `frontend/src/app/terms`, `privacy` |
| Search indexing | Off (`NOINDEX=1`) | `.env` |

Not built in this release (SRS "LATER"): payment gateway, e-signature, Instagram API integration, WhatsApp/SMS, calendar availability and casting calls.
