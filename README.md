# Berga

Berga is a self-hosted, smart RSS reader that gives you full control over your content and your data. Built aiming privacy and power, Berga uses an open-source recommendation algorithm to rank, aggregate, and organize your feeds - while remaining fully customizable and even optional.

Berga learns your preferences automatically through NLP-powered vector affinity, surfacing the most relevant content to you. At the same time, you can fine-tune or override every aspect of the algorithm: boost topics you care about, suppress ones you don't, or disable personalization entirely.

Deploy with Docker and access Berga from any browser, install it as a PWA on mobile, or use the native Android app.

## Screenshots

<p align="center">
  <img src="docs/img/desktop.png" alt="Berga on desktop — home feed with the Mota AI chat panel" width="78%" />
  <img src="docs/img/mobile.jpeg" alt="Berga on mobile — personalized For You feed" width="19%" />
</p>
<p align="center"><sub>Home feed and Mota chat on desktop · personalized “For You” feed on mobile</sub></p>

## Features

### Smart Recommendations
- NLP-powered recommendation engine based on vector affinity between content and your preferences
- Like, dislike, and save articles to train your personalized feed
- Fully tunable algorithm — manually boost or suppress any topic
- Cold-start and chronological fallback modes for new users
- Publisher diversity controls to avoid echo chambers

### AI-Powered Tools
- **Mota** — AI chatbot that searches your feeds and the web (local, online, or mixed modes)
- Article summarization with a single click (SSE streaming)
- Weekly event clustering with AI-generated headlines
- Similar article discovery via vector search

### Feed Management
- Smart RSS/Atom feed discovery — crawl any URL to find feeds automatically
- Search the web for new feeds by topic (DuckDuckGo integration)
- Organize feeds into nested folders
- Import and export OPML files
- Multi-user support with fully isolated data

### Reader Experience
- Built-in article reader with text extraction and HTML rendering
- Infinite scroll and responsive design for desktop and mobile
- Customizable themes and fonts (Inter, Figtree, Karla, Manrope, Newsreader, Playfair Display, Vollkorn)
- Available as a PWA or native Android app (Capacitor)

### Privacy & Control
- Fully self-hosted — your database never leaves your server
- Open-source recommendation algorithm you can inspect and modify
- Automatic daily database backups with retention, restorable as plain SQL
- SSRF protection for feed URLs
- JWT-based authentication with secure httponly cookies

### Internationalization
- Available in English, French, Spanish, German, and Portuguese
- Localized LLM prompts and search results per language

## Quick Start
### 1. Clone the Repository
```bash
git clone https://github.com/your-org/berga.git
cd berga
```

### 2. Configure environment variables
```
cp .env.example .env
nano .env
```

### 3. Start docker
```
docker compose up -d 
```

Everything is done! You can start using Berga!!

## Backups & Restore

Berga backs up its MySQL database automatically once a day (02:00 UTC) into the
`backup_data` Docker volume. Each backup is a single compressed file of plain
SQL — no proprietary format — so it can be restored with any MySQL/MariaDB
client, even without Berga. Consistency is guaranteed while Berga keeps
running: the dump uses the same consistent-snapshot mechanism as
`mysqldump --single-transaction`, so nothing is blocked and nothing is
half-written.

### What is backed up

Your entire MySQL database: users, feeds, subscriptions, read state,
recommendation tuning and statistics. Backups are pruned automatically: the 7
most recent dumps plus one per ISO week are always kept.

### What is not backed up (and why that is safe)

- **Qdrant** (embeddings) — regenerable from the MySQL data with the built-in
  `reembed_all` job if ever needed.
- **Redis** (caches and old chat summaries) — regenerable by design.

### Where the backups live

Inside the `backup_data` volume, on your own server — they never leave it:

```bash
docker volume inspect berga_backup_data   # "Mountpoint" shows the host path
ls /var/lib/docker/volumes/berga_backup_data/_data/
```

### Creating a backup right now (optional)

Backups run by themselves every day; to also create one on demand:

```bash
docker compose exec -T backend python -c \
  "from system.backup import run_mysql_backup; print(run_mysql_backup())"
```

### Restoring a backup

Nothing needs to be installed on the host — the MySQL container already ships
the `mysql` client. From the folder containing your `.env`:

```bash
# Load credentials from .env
export $(grep -E '^DB_(USER|PASSWORD|NAME)=' .env | xargs)

gunzip -c /var/lib/docker/volumes/berga_backup_data/_data/berga_db_<date>.sql.gz \
  | docker compose exec -T mysql mysql -u"$DB_USER" -p"$DB_PASSWORD" "$DB_NAME"

docker compose restart backend   # so pools and caches pick up the restored data
```

> **Tip:** test your backup once in a scratch database
> (`docker compose exec mysql mysql -e "CREATE DATABASE db_restore_test"`)
> so you know the restore works before you ever need it — a backup that was
> never restored is just a hope.
