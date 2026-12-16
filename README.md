# ⚽ KAMMELNA | كملنا

<div align="center">

### YOUR GAME. YOUR PEOPLE.

**ناقصكم لاعب؟ كملنا.**

A smarter way to connect, play, compete, and grow together.

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Django](https://img.shields.io/badge/Django-Web_Framework-092E20?style=for-the-badge&logo=django&logoColor=white)](https://www.djangoproject.com/)
[![JavaScript](https://img.shields.io/badge/JavaScript-ES6-F7DF1E?style=for-the-badge&logo=javascript&logoColor=black)](https://developer.mozilla.org/en-US/docs/Web/JavaScript)
[![GitHub](https://img.shields.io/badge/GitHub-Collaboration-181717?style=for-the-badge&logo=github&logoColor=white)](https://github.com/)

</div>

---

## 🔵 About KAMMELNA

**KAMMELNA** is an all-in-one sports community and marketplace platform designed to bring players, stadium owners, organizers, and sports service providers together.

Whether you're looking for a player to complete your team, a stadium to book, a tournament to join, or a sports professional to work with — KAMMELNA brings everything together in one place.

Our mission is simple:

> Make sports more accessible, connected, and enjoyable for everyone.

---

## 🚀 What Can You Do With KAMMELNA?

<table>
<tr>
<td width="50%">

### 🏟️ Stadium Marketplace
- Discover sports facilities.
- Search by city, type, and price.
- View stadium details and photos.
- Manage stadium listings.

</td>
<td width="50%">

### 📅 Smart Bookings
- Check available time slots.
- Book stadiums online.
- Manage your reservations.
- Prevent booking conflicts.

</td>
</tr>
<tr>
<td width="50%">

### ⚽ Open Matches
- Discover available matches.
- Create your own matches.
- Join or leave a game.
- Automatic waiting lists.

</td>
<td width="50%">

### 🧠 AI Team Balancer
- Generate balanced teams.
- Consider player ratings.
- Distribute players by position.
- Improve match fairness.

</td>
</tr>
<tr>
<td width="50%">

### 🏆 Tournaments
- Organize tournaments.
- Register teams.
- Generate knockout brackets.
- Create tournament posters.

</td>
<td width="50%">

### 🛍️ Sports Marketplace
- Find photographers.
- Book referees.
- Connect with commentators.
- Discover jersey designers.

</td>
</tr>
<tr>
<td width="50%">

### 🎨 Jersey Designer
- Customize team jerseys.
- Choose colors.
- Add player names and numbers.

</td>
<td width="50%">

### 🤖 AI Sports Assistant
- Discover sports opportunities.
- Find relevant stadiums and matches.
- Get assistance with platform features.

</td>
</tr>
</table>

### ⭐ More Features

- **Player Passport:** Digital sports identity and player statistics.
- **QR Attendance:** Secure match check-in.
- **Player Reviews:** Rate and review players after matches.
- **MVP Voting:** Vote for the most valuable player.
- **Personal Dashboard:** Manage your sports activities in one place.
- **AI Poster Generator:** Create promotional match and tournament posters.

---

## 💡 Why KAMMELNA?

| Traditional Experience | With KAMMELNA |
|---|---|
| Searching manually for players | Discover and join open matches |
| Calling stadiums to check availability | Browse and book stadiums |
| Random team distribution | AI-assisted balanced teams |
| Managing tournaments manually | Digital tournament management |
| Searching across different providers | One sports services marketplace |

---

## 🎨 Brand Identity

<div align="center">

| Color | Brand Role | Hex Code |
|:---:|---|:---:|
| <img src="https://dummyimage.com/35x35/101D3A/101D3A.png" width="35" height="35" alt="Navy Blue"> | Navy Blue | `#101D3A` |
| <img src="https://dummyimage.com/35x35/1677FF/1677FF.png" width="35" height="35" alt="Electric Blue"> | Electric Blue | `#1677FF` |
| <img src="https://dummyimage.com/35x35/FFFFFF/FFFFFF.png" width="35" height="35" alt="White"> | White | `#FFFFFF` |

**Design Direction:** Bold · Energetic · Modern · Sports Technology

</div>

---

## 🛠️ Technology Stack

| Technology | Usage |
|---|---|
| Python | Backend development |
| Django | Web application framework |
| Django ORM | Database operations |
| HTML5 | Frontend structure |
| CSS3 | Styling and responsive layouts |
| JavaScript | Interactive functionality |
| SQLite / PostgreSQL | Database |
| Git & GitHub | Version control and collaboration |
| AI APIs | Intelligent platform features |

---

## 📂 Project Architecture

```text
KAMMELNA/
│
├── config/             # Django project configuration
│
├── accounts/           # Authentication and player profiles
├── stadiums/           # Stadium marketplace
├── bookings/           # Stadium reservations
├── matches/            # Open matches and participants
├── teams/              # Teams and AI team balancing
├── tournaments/        # Tournament management
├── marketplace/        # Sports service providers
├── reviews/            # Player reviews and MVP voting
├── ai_assistant/       # AI-powered services
├── dashboard/          # User dashboards
│
├── templates/          # HTML templates
├── static/             # CSS, JavaScript and assets
├── media/              # Uploaded media files
│
├── .env.example
├── .gitignore
├── requirements.txt
├── manage.py
└── README.md
```

*The architecture may evolve as the project develops.*

---

## ⚙️ Getting Started

Follow these steps to run KAMMELNA locally.

### Prerequisites

- Python 3.12+
- Git
- pip

### 1. Clone the repository

```bash
git clone https://github.com/OWNER-USERNAME/KAMMELNA.git

cd KAMMELNA
```

### 2. Create a virtual environment

```bash
python3 -m venv .venv
```

### 3. Activate the environment

**macOS / Linux**

```bash
source .venv/bin/activate
```

**Windows**

```bash
.venv\Scripts\activate
```

### 4. Install dependencies

```bash
pip install -r requirements.txt
```

### 5. Configure environment variables

Create a `.env` file in the project root using `.env.example` as a reference.

Example:

```env
SECRET_KEY=your-secret-key
DEBUG=True
SITE_URL=http://127.0.0.1:8000
# Email (booking status and match messages). Without EMAIL_BACKEND, emails are printed in the terminal.
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.example.com
EMAIL_HOST_USER=no-reply@example.com
EMAIL_HOST_PASSWORD=your-smtp-password
# SMS: console (default, prints to the terminal), unifonic or taqnyat
SMS_BACKEND=console
# AI assistant (Claude API)
ANTHROPIC_API_KEY=your-anthropic-api-key
```

**Important:** Never upload your actual `.env` file or expose API keys.

### 6. Apply database migrations

```bash
python manage.py migrate
```

### 7. Create an administrator account

```bash
python manage.py createsuperuser
```

### 8. (Optional) Create demo accounts

```bash
python manage.py seed_demo
```

Creates `demo_player`, `demo_owner`, `demo_organizer` and `demo_provider`, five approved demo stadiums owned by `demo_owner` with a few bookings, and a filled player area: teams, open and finished matches with ratings and MVP votes, two tournaments, marketplace services and notifications. The shared demo password is printed by the command. Development only.

### 9. Start the development server

```bash
python manage.py runserver
```

Open your browser:

**http://127.0.0.1:8000/**

---

## 🏟️ Stadiums & Bookings (Phase 2)

| Page | URL | Who |
|---|---|---|
| Stadium search & filters | `/stadiums/` | Everyone |
| Stadium details, day picker & free slots | `/stadiums/<id>/` | Everyone |
| Confirm a booking | `/bookings/new/<stadium-id>/` | Signed-in users |
| My bookings (upcoming / played / cancelled) | `/bookings/` | Signed-in users |
| Booking details & cancellation | `/bookings/<reference>/` | Booker, stadium owner, staff |
| Owner dashboard | `/stadiums/mine/` | Stadium owners |
| Add / edit stadium, working hours, photos, bookings | `/stadiums/new/`, `/stadiums/<id>/edit/`, `/hours/`, `/photos/`, `/bookings/` | Stadium owners |

**Booking rules**

- New stadiums start as *pending*; an admin approves them from Django Admin before players can see or book them. Owners can pause bookings at any time.
- Slots come from each day's working hours and the stadium's slot length (60, 90 or 120 minutes). Closing at or before the opening time means after midnight (e.g. 4 PM – 2 AM).
- A booking is 1 to `BOOKING_MAX_SLOTS` consecutive free slots, no further ahead than `BOOKING_WINDOW_DAYS`, and never in the past.
- Overlaps are blocked three ways: the stadium row is locked while booking, overlapping confirmed bookings are rejected, and a database constraint stops two confirmed bookings starting on the same slot. A player also can't hold two bookings at the same time.
- Players can cancel up to `BOOKING_CANCEL_HOURS` before the start. Owners and staff can cancel any upcoming booking, with a reason the player sees.
- Payment is collected at the stadium; online payment is a future enhancement.

The three rule values are set in `.env` (see `.env.example`).

**Booking status messages**

Every status change (request received, confirmed, accepted, rejected, cancelled, attendance recorded) reaches the player in the app, and also by email and SMS, in Saudi dialect, once those are turned on with `NOTIFY_BY_EMAIL=True` and `NOTIFY_BY_SMS=True` in `.env` (both off for now; password-reset emails are sent either way). Players turn email or SMS off from `/me/settings/`. Emails and SMS go out after the booking is saved, and a failed send never breaks a booking.

SMS uses `SMS_BACKEND`: `console` prints messages in the server terminal (the default, nothing is sent), `unifonic` needs `SMS_UNIFONIC_APP_SID` and `SMS_SENDER`, `taqnyat` needs `SMS_TAQNYAT_TOKEN` and `SMS_SENDER`.

---

## 👤 Player Area

Players sign in with their phone number (the field starts with 🇸🇦 +966) or their email, and land on their dashboard. Forgot the password? «نسيت كلمة السر؟» on the login page emails a one-time reset link (valid for one hour).

| Page | URL |
|---|---|
| Home: stats, next match, joined matches, team invites, suggested matches | `/me/` |
| Find matches (city, district, pitch size, date, level, fee, free spots) | `/matches/` |
| Match: players, join / leave, waiting list, QR check-in, ratings, MVP vote | `/matches/<id>/` |
| Open one of my bookings as a match | `/matches/new/` |
| My bookings (upcoming / completed / cancelled) | `/bookings/` |
| Teams: create, invite, join, captain, history, AI team balancer | `/teams/` |
| Tournaments: register a team, rules, schedule, results, knockout bracket | `/tournaments/` |
| Sports marketplace: photographers, referees, commentators, kit designers | `/market/` |
| Player passport (public, shareable) | `/p/<username>/` |
| AI assistant | `/assistant/` |
| Notifications and settings | `/me/notifications/`, `/me/settings/` |

**Match rules**

- A match is a confirmed booking its owner opens to other players. Cancelling or rejecting the booking cancels the match and tells everyone who joined.
- When a match is full, new players join the waiting list. When a player leaves, the first in line is promoted and gets an SMS.
- Each player gets a QR code; the organizer scans it from two hours before the start until the end.
- After the match, players who played together can rate each other (1–5, with a comment) and vote for one MVP, for `MATCH_VOTE_HOURS` (48 by default). Nobody rates or votes for themselves. MVP results show once voting closes; ties share the award.

**Smart team balancer** (`/matches/<id>/balance/`). The organizer splits a match's players into 2, 3 or 4 teams (3+ teams need 3 players per team). It is a plain algorithm, not an AI model, so the same players always give the same split, and it needs no API key:

- Each player's strength is their own level (1–5) blended with the ratings other players gave them; the more ratings, the more they count.
- Goalkeepers are spread first, then players go to the weakest team that has room, then the algorithm tries swapping pairs between teams until no swap makes the teams closer. Team sizes never differ by more than one.
- A **balance score** out of 100 explains the result: the gap in average strength, team sizes, goalkeepers, and positions that ended up uneven. Tips under it are worked out from the real split (a team with no keeper, no defender, players without a position, the one swap that would help most), and a keeper on the waiting list is suggested by name.
- The organizer can generate, try another split, move players by hand, reset, and **confirm**. Until they confirm, the split is a draft in their session only; confirming saves the teams, which then show on the match page for every player. If someone joins or leaves, the draft is dropped and made again.

**Match and tournament posters** (`/posters/match/<id>/`, `/posters/tournament/<id>/`). The organizer (or staff) picks a layout (إضاءة، الملعب، تذكرة), a size (1080×1350 post, 1080×1920 story, 1080×1080 square) and colors, sees a live preview, downloads it as PNG or saves it. Posters are **template designs drawn by the server with Pillow**, in the site's own colors and fonts, from the event's real data (title, date, time, stadium, level, spots left, fee, prize, a QR code to the page). They are not AI art. Arabic is shaped with `arabic-reshaper` and ordered with `python-bidi`; the fonts (IBM Plex Sans Arabic, Oswald) are bundled in `posters/fonts/` under the SIL Open Font License. A saved poster is marked when the match or tournament changes after it was made.

Optionally, an AI image service can paint only the *background picture* behind the design (`POSTER_IMAGE_PROVIDER=openai`, meaning any OpenAI-compatible images API, with `POSTER_IMAGE_BASE_URL`, `POSTER_IMAGE_MODEL`, `POSTER_IMAGE_API_KEY`). It is off by default. Words and numbers are never left to the image model, and if the service fails or times out the poster is saved with the design background.

**AI assistant.** It answers only from the platform's data through read-only tools: matches, one match's details, stadiums and free slots, tournaments, services, the player's profile, stats and recent matches, their schedule, their teams (member lists only for teams they're in), and the platform's rules (booking, cancellation, joining, ratings, tournaments, teams), taken from the real settings. It never makes up matches, prices or times, and it can't book, pay or cancel for anyone.

- Safety: text from the database (titles, comments, team names) is treated as data, never as instructions; tool arguments are checked against each tool's schema; a player only reaches their own private data.
- Limits: `ASSISTANT_RATE_LIMIT` questions per player per hour (default 30), `ASSISTANT_MAX_TURNS` per conversation (default 20), and `ASSISTANT_TIMEOUT` seconds per request to the AI provider (default 45).
- After each answer, follow-up question chips are suggested from the tools that answer used. Pick the AI behind it with `ASSISTANT_PROVIDER` in `.env`:

| Provider | Cost | Setup in `.env` |
|---|---|---|
| `claude` (default) | Paid | `ANTHROPIC_API_KEY` from https://console.anthropic.com (model: `ASSISTANT_MODEL`, default `claude-opus-5-5`) |
| `gemini` | Free tier | `ASSISTANT_API_KEY` from https://aistudio.google.com/apikey |
| `groq` | Free tier | `ASSISTANT_API_KEY` from https://console.groq.com/keys |
| `ollama` | Free, runs on your computer | Install Ollama and run `ollama pull qwen3`; no key |
| `custom` | Depends | Any OpenAI-compatible API: `ASSISTANT_BASE_URL`, `ASSISTANT_FREE_MODEL`, `ASSISTANT_API_KEY` |

`ASSISTANT_FREE_MODEL` overrides the default model of `gemini`, `groq` or `ollama`. Free tiers have rate limits; when one is reached, players see a short "try again in a minute" message. Restart the server after changing `.env`.

---

## 🔭 Scouts & Talent Discovery

**Scouts have their own account type.** At signup, pick «كشّاف مواهب»: the account lands on the scout dashboard (`/scouting/`) with its own sidebar (discover, watchlists, compare, alerts, notes, requests, scout profile), like stadium owners have theirs. Scout accounts don't book stadiums or join matches, have no player passport, and never appear in player searches; they can still browse public match and tournament pages. A scout profile holds the club or academy, city, positions and age groups of interest, experience and a short bio. Scout accounts are **verified as soon as they're created**. Staff can withdraw a scout's verification (Django admin → ملفات الكشافين → actions), which stops that scout from finding or contacting players, and restore it the same way.

**Players decide everything** at `/me/scouts/privacy/`. All sharing is off until they turn it on, and changes apply at once:

| Setting | What it allows |
|---|---|
| Show me in talent discovery | Scouts can find the player and open their scout page |
| Passport / stats | The public passport link and the numbers (matches played, players' rating, MVP, attendance, titles) |
| Upcoming matches / confirmed sessions | Day and time of matches they joined and confirmed stadium bookings, and alerts to scouts who follow them |
| Venue | The stadium name and city for those activities (otherwise only day and time) |
| Contact requests / trial invitations | Whether scouts can message or invite them |

Never shared: phone, email, live location, home address, booking references or pending/cancelled bookings. **Minors are protected:** a player appears to scouts only with a date of birth showing they are 18 or older. Under-18s, and players without a date of birth, can't turn discovery on, and are filtered out of every scout query even if a flag was set some other way. Guardian consent isn't built, so these features stay off for minors.

**For scouts** (`/scouting/`):
- **Discover players**: search by name (case-insensitive) and filter by city, position, age group, rating range, minimum matches, played in the last 30 days, or has a shared upcoming activity; sort by rating, matches, latest activity or name. 12 results per page, filtered in the database.
- **Player page**: only what the player shares. Goals and assists aren't recorded on KAMMELNA, so they show as «غير متوفر», never as zero.
- **Watchlists**: as many private lists as you like (create, rename, delete), each player with a priority, a short note and an alerts switch; move players between lists, search and sort within a list.
- **Private scouting notes**: technical, tactical and physical (1–5), strengths, areas to improve, overall assessment, priority. Only their author sees them, and they never affect the player's public rating.
- **Compare** up to 4 watched players side by side; missing data is marked, not counted as zero.
- **Activity alerts**: when a followed player who shares activities joins a match or gets a stadium booking confirmed, the scout gets an in-app notification with the day, time and (if shared) venue. If the activity is cancelled, the player leaves, or the booking is cancelled or rejected, only scouts who got the first alert are told. Pending, rejected and rolled-back bookings never alert anyone, and every alert is recorded once, so nothing is sent twice. SMS is used only if the scout opts in and `NOTIFY_BY_SMS` is on.
- **Reminders** before shared activities at `SCOUT_REMINDER_HOURS` (default 24 and 3 hours). Run `python manage.py send_scout_reminders` every 15 minutes from cron; it sends only the nearest reminder and re-checks consent, cancellation and the watchlist first.
- **Contact requests and trial invitations** (club, academy, training session, talent assessment, with an optional date, venue and instructions). The player accepts, declines, blocks or reports from `/me/scouts/`. The scout never gets the player's phone or email; the scout leaves their own contact, shown to the player only after they accept. One pending request of each kind per player, `SCOUT_REQUESTS_PER_DAY` per scout, and requests expire after `SCOUT_REQUEST_EXPIRY_DAYS`. An invitation never books or registers anything.

Every check runs on the server. Scout page views are limited to `SCOUT_VIEWS_PER_HOUR` against bulk harvesting. Verification decisions, privacy changes, watchlist changes, requests, replies, reports, blocks and refused access attempts are written to an audit log (admin → سجل الكشافين), without message contents.

Alerts hook into matches and bookings through `post_save` signals that wait for the transaction to commit (`scouting/signals.py`), so they cover every path (joining, promotion from the waiting list, leaving, removal, cancellation, owner accept/reject) without changing those services. There is no AI in the scout features.

Tests: `python manage.py test scouting`.

---

## 🪪 Digital Player Passport

Players can keep their KAMMELNA Player Passport on their phone as a membership card on the home screen.
The section **«جوازي الرقمي»** sits on the player's own passport page (`/me/passport/`): a live preview of the
card, the membership number, and a QR code to open the card on the phone.

**On the card:** name, photo (or initials), membership number (`KM-XXXXXXXX`, random — never the database id),
sport, position, city, matches played, MVP awards, average rating (only once the player has ratings), member
since, and a QR code that opens the public passport. It shows only what the public passport already shows:
no phone, email, notes or private data. KAMMELNA doesn't record goals or assists and has no player
verification, so those are **not** on the card (never shown as zero). Scouts and stadium owners get no card.

**Code:** the `wallet` app — `data.py` (card content), `services.py` (section, phone link, card link),
`images.py` (icon and photo), `views.py`. One `WalletPass` per player: the membership number and the secret
of the card link.

### Opening the card on the phone

On a computer, the section shows a QR code: the player points the phone camera at it and the card opens, with
no login on the phone. The code is a signed link (`/wallet/add/<token>/`, Django signing) that names only the
membership number and expires after 15 minutes; an expired or altered link shows a page to refresh or log in
(`/me/wallet/add/`). On a phone, *افتح بطاقتي على الجوال* opens the card directly.

### The home-screen card

The card lives at `/wallet/card/<membership number>/<secret>/`: a full-screen page the player adds to the
iPhone home screen (Share → Add to Home Screen) or installs on Android. It has its own icon and web manifest,
is drawn from live data on every open (so it's always current), and a small service worker keeps the last copy
for offline use. The player can retire the link from the passport page («ألغِ رابط بطاقتي القديم»). The page
and the photo are reachable only with the secret link, `noindex` and private-cached.

### Tests

```bash
python manage.py test wallet
```

---

## 🔔 Smart Notifications, iPhone App & Apple Watch

One notification system for the website, the installable iPhone/Android app (PWA) and Apple Watch (through
the iPhone). It needs **no Apple Developer membership**: it uses standard Web Push.

### Architecture

Everything goes through `notifications.services.notify(user, kind, title, body, url, key=...)`. In order:

1. **Relevance:** the category of `kind` must apply to the account (`notifications/categories.py`). A scout
   never gets booking notes, a stadium owner never gets match notes, only staff get admin notes.
2. **Preferences:** the user's choice for that category and channel (`notifications/preferences.py`).
3. **Idempotency:** a non-empty `key` is unique per user (database constraint), so a reminder, a "match is
   full" or an MVP result is sent once.
4. **Safe destination:** only internal paths are kept (`safe_url`); anything else is dropped.
5. **Delivery after commit:** push, email and SMS run in `transaction.on_commit`. If the business transaction
   rolls back, nothing is sent; if delivery fails, the booking or match join stays saved.

**Who receives what** is decided by the user's real relationship to the event, in `notifications/routing.py`
(plus the existing `notify` calls in each app). It does not depend on the dashboard the user is on.
`notify_many` sends to several users once each, so someone reached through two relationships gets one
notification.

| Event | Player | Organizer of the match/tournament | Stadium owner (own stadium only) | Scout | Admin (staff) |
|---|---|---|---|---|---|
| Join match / waiting list / promoted / removed | ✓ | joined, waiting, left, full | – | only with the player's consent (existing scouting alerts) | – |
| Match details changed / cancelled | ✓ joined & waiting | – | – | consent-based | – |
| Booking created / accepted / rejected / cancelled / attendance | ✓ | – | ✓ new & cancelled | consent-based | – |
| Reminders before matches and bookings | ✓ (time chosen by the player) | – | – | consent-based (existing) | – |
| Team invitation, joined, left, removed, captaincy | ✓ | captain: joined / left | – | – | – |
| Tournament registration, start, champion | ✓ team members | registered, withdrawn, full | – | – | – |
| Rating received, MVP nomination, MVP result | ✓ | – | – | – | – |
| Scout contact request / trial invitation | ✓ | – | – | answer accepted / declined | – |
| Scout verification decision | – | – | – | ✓ | – |
| Stadium submitted / resubmitted | – | – | – | – | ✓ |
| Stadium approved / needs changes, new review | – | – | ✓ | – | – |
| Player reports a scout | – | – | – | – | ✓ |
| Marketplace request and status | requester | – | – | – | – |
| Password changed (account safety) | ✓ every account | | | | |

A provider receives marketplace requests for their own services. Scout notifications about a player's
activity keep every existing rule: the player's explicit sharing consent, revocation, blocks, and no venue
details without consent (see *Scouts & Talent Discovery*).

**Not wired, because the platform has no such feature yet:** booking or match rescheduling, payments,
attendance issue reports, scout verification requests, and scouts' saved searches.

### Categories and preferences

`/notifications/settings/` lists only the categories that apply to the account. For each category there are
three switches: **in the site** (off means nothing is sent at all), **push**, and **email**. The email switch
appears only when `NOTIFY_BY_EMAIL` is on.

Other settings:
- **Quiet hours:** no pushes in that window. Notifications are still saved in the site.
- **Reminder time:** off, 1 h, 3 h (the default) or 24 h before a match or booking.
- **Lock-screen previews:** when off, the lock screen and the watch show only "you have a new notification".

*Account safety* and *Admin* can't be turned off, and they ignore quiet hours. A preference can only reduce
notifications: it never overrides privacy or consent.

Categories: المباريات، الحجوزات، التذكيرات، الفرق، البطولات، أدائي، الكشافين، ملاعبي، السوق الرياضي،
إعلانات كملنا، الإدارة، أمان الحساب.

### Notification center

`/notifications/` works for every role, including stadium owners, inside their own dashboard. It has:
- category tabs with unread counts, and an all / unread filter
- open (marks as read, then goes to the page), mark one as read, mark all as read (per category), and dismiss
- 20 per page, with indexes on `(user, -created_at)` and `(user, kind, -created_at)`

Viewing the list doesn't mark notifications as read. The bell in the top bar shows the unread count. The
old address `/me/notifications/` redirects here.

### Installable app (PWA)

- `/manifest.webmanifest` (standalone, RTL, theme `#07060B`, icons 192/512 and maskable)
- `/sw.js` (scope `/`)
- `/offline/`
- `apple-touch-icon` and the Apple web-app meta tags in `base.html`

The service worker always loads pages from the network. Offline, it shows the offline page. It never stores
signed-in pages, so nothing private stays on the device. **HTTPS is required in production**: service
workers and push only work on `https://` (or `localhost`).

**Install on iPhone:** open the site in Safari → Share → **Add to Home Screen** → open KAMMELNA from the
icon. On Android, Chrome offers **Install app**.

### Web Push

The code is `notifications/push.py`, using only `cryptography`:
- payload encryption to RFC 8291 (aes128gcm), checked against the RFC's test vector
- VAPID signing to RFC 8292 (ES256)

The flow:
1. The browser subscribes only after the user presses **فعّل التنبيهات على هالجهاز**.
2. The subscription is saved for that user (`PushSubscription`, several devices per user, at most
   `WEBPUSH_MAX_DEVICES`).
3. The page says notifications are on only after the server confirmed it.

Delivery rules:
- Endpoints must be `https` addresses of known push services (`WEBPUSH_ALLOWED_HOSTS`). The server never
  posts anywhere else.
- `404`/`410` removes the device. `429`/`5xx`/network errors are retried (3 attempts). A device is removed
  after 5 failed deliveries in a row.
- The payload has a one-line title (≤ 60 characters), then a body that starts with a one-line summary and
  continues with the notification's details, one per line (≤ 900 characters, always one encrypted
  record). The lock screen shows the start. Opening it on the iPhone, or scrolling on the Apple Watch, shows
  everything: for a scout request, the message and how to reach the scout. With lock-screen previews off,
  only "you have a new notification" is shown. Payloads never include the player's email, phone or internal
  ids.
- Tapping a notification opens its KAMMELNA page. Pushes run on a background thread
  (`WEBPUSH_BACKGROUND`).

Set it up:

```bash
python manage.py generate_vapid_keys     # prints the three lines below; put them in the server's .env
# WEBPUSH_VAPID_PUBLIC_KEY=...
# WEBPUSH_VAPID_PRIVATE_KEY=...   (secret, never commit)
# WEBPUSH_VAPID_SUBJECT=mailto:you@example.com
python manage.py send_notification_reminders   # cron every 15 minutes: reminders + MVP results; prints push status
```

### iOS and Apple Watch

- iPhone Web Push needs **iOS/iPadOS 16.4 or later**, and KAMMELNA **added to the Home Screen** and opened
  from there. Safari tabs can't receive pushes.
- The user must allow notifications. If they deny it, the settings page explains how to re-enable it in
  iOS Settings.
- **Apple Watch:** there is no watchOS app. A paired Apple Watch shows KAMMELNA notifications through iOS
  notification mirroring. iOS decides where a notification appears (usually the watch when the iPhone is
  locked and the watch is worn). Django can't control or guarantee that, and the same notification may not
  appear on both devices. The title and the first line are kept short so they read well on the watch; the
  details follow below them.
- Behavior differs between iOS versions and browsers. Nothing promises identical delivery everywhere.

### Local testing

```bash
python manage.py migrate
python manage.py test notifications      # routing, preferences, center, push (mocked), PWA
```

Push works on `localhost` in desktop Chrome or Firefox once VAPID keys are set. To test on an iPhone you
need an `https` address, for example a tunnel. Add it to `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` and
`SITE_URL`.

---

## 🤝 Contributing & Team Collaboration

KAMMELNA is developed collaboratively using GitHub.

We follow the **Fork & Pull Request** workflow to maintain a clean and organized codebase.

### Contribution Workflow

**01 — Fork the Repository**

Click the `Fork` button on the original GitHub repository.

**02 — Clone Your Fork**

```bash
git clone https://github.com/YOUR-USERNAME/KAMMELNA.git

cd KAMMELNA
```

**03 — Connect the Original Repository**

```bash
git remote add upstream https://github.com/OWNER-USERNAME/KAMMELNA.git
```

**04 — Create a Feature Branch**

```bash
git checkout -b feature/your-feature-name
```

Examples:

```bash
git checkout -b feature/stadium-booking
git checkout -b feature/ai-team-balancer
git checkout -b feature/player-profile
```

**05 — Commit Your Changes**

```bash
git add .

git commit -m "Add stadium booking functionality"
```

**06 — Push Your Branch**

```bash
git push origin feature/your-feature-name
```

**07 — Submit a Pull Request**

Open your fork on GitHub and create a Pull Request targeting the original repository's `main` branch.

The repository owner will review the changes before merging.

### Keep Your Fork Updated

Before starting new work:

```bash
git checkout main

git fetch upstream

git merge upstream/main

git push origin main
```

Then create a new feature branch.

### Development Guidelines

- Never commit directly to `main`.
- Use descriptive branch names.
- Keep commits focused and meaningful.
- Include migrations when changing Django models.
- Test your changes before submitting a Pull Request.
- Do not commit `.env`, virtual environments, or local database files.
- Coordinate changes to shared models and application structure.

---

## 🔐 Security & Business Logic

KAMMELNA is designed with essential security and business rules:

- Role-based access control.
- Stadium ownership verification.
- Booking conflict prevention.
- Booking date and availability validation.
- Duplicate match participation prevention.
- Automatic waiting list promotion.
- Review and voting eligibility checks.
- Secure QR attendance tokens.
- Protected environment variables and API credentials.

---

## 🗺️ Project Roadmap

Our roadmap outlines the development journey of **KAMMELNA**, from building the core sports platform to introducing AI-powered features and expanding the sports community.

### 🏗️ Phase 1 — Foundation & User Management
- [x] Initialize Django project and application structure.
- [x] Configure database and environment variables.
- [x] Implement user registration and authentication.
- [x] Build player profiles and profile management.
- [x] Implement user roles and permissions.
- [x] Design the main responsive interface.

### 🏟️ Phase 2 — Stadium Marketplace & Bookings
- [x] Create stadium management system.
- [x] Build stadium listings and details pages.
- [x] Implement stadium search and filtering.
- [x] Allow stadium owners to manage their facilities.
- [x] Implement stadium availability and working hours.
- [x] Build booking and cancellation functionality.
- [x] Prevent overlapping reservations.

### ⚽ Phase 3 — Matches & Sports Community
- [x] Create and manage open matches.
- [x] Allow players to join and leave matches.
- [x] Implement automatic waiting lists.
- [x] Automatically promote waiting players when a spot becomes available.
- [x] Build match participant management.
- [x] Implement player reviews and ratings.
- [x] Add MVP voting.
- [x] Implement QR-based attendance verification.

### 🧠 Phase 4 — AI & Smart Sports Features
- [x] Develop AI-assisted team balancing.
- [x] Generate balanced teams based on player ratings and positions.
- [x] Build an AI sports assistant.
- [x] Generate match and tournament posters.
- [x] Integrate AI services into the platform.

### 🏆 Phase 5 — Teams & Tournaments
- [x] Create and manage sports teams.
- [x] Implement team membership management.
- [x] Build tournament creation and registration.
- [x] Generate knockout tournament brackets.
- [x] Manage tournament matches and results.
- [x] Add tournament statistics.

### 🛍️ Phase 6 — Sports Services Marketplace
- [ ] Create sports service provider profiles.
- [ ] Add photographer listings.
- [ ] Add referee and commentator services.
- [ ] Add jersey design services.
- [ ] Implement service discovery and booking.
- [ ] Build the interactive jersey customizer.

### 👤 Phase 7 — Player Experience & Dashboard
- [ ] Build the digital Player Passport.
- [ ] Display player statistics and achievements.
- [ ] Show match history and performance.
- [ ] Create personalized user dashboards.
- [ ] Add activity summaries and notifications.

### 🚀 Phase 8 — Testing & Final Release
- [ ] Test authentication and permissions.
- [ ] Test booking and match business rules.
- [ ] Validate AI-powered features.
- [ ] Test forms and user interactions.
- [ ] Fix bugs and improve performance.
- [ ] Optimize responsive layouts.
- [ ] Customize Django Admin.
- [ ] Finalize documentation.
- [ ] Prepare the project demonstration.

---

### 🔮 Future Enhancements

Features planned for future versions:

- [ ] Online payment integration.
- [ ] Real-time messaging and notifications.
- [ ] Advanced player performance analytics.
- [ ] Live match updates.
- [ ] Advanced tournament statistics.
- [ ] Mobile application.
- [ ] Personalized sports recommendations.

---

### 🎯 Development Goal

Build a complete, user-friendly sports ecosystem that connects people through sports, simplifies sports activities, and makes finding your next game easier.

**KAMMELNA — YOUR GAME. YOUR PEOPLE.**

---

## 👥 The Team

| Member | Role |
|---|---|
| Mustafa Osama Al Ali | Developer |
| Murad Musa Al Shehri | Developer |

---

## 🎓 Project Information

KAMMELNA is a collaborative software engineering project focused on building a practical sports platform using Django, modern web technologies, database design, and AI-powered features.

---

<div align="center">

# ⚽ KAMMELNA

### كملنا

**YOUR GAME. YOUR PEOPLE.**

ناقصكم لاعب؟ كملنا.

*Built for the love of the game.*

</div>