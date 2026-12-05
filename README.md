# Crimson

Crimson finds cryptocurrency investment scam websites (HYIPs: sites that promise high daily returns on crypto deposits) soon after they get a TLS certificate, collects the wallet addresses they use to take deposits, and reports both to Scam Busters. It is based on the WWW '25 paper *"The Poorest Man in Babylon: A Longitudinal Study of Cryptocurrency Investment Scams"* (Muzammil et al.), code at [pragseclab/Crimson](https://github.com/pragseclab/Crimson).

This repository holds everything needed to rebuild Crimson from nothing on new VMs: the code, the systemd units, the server configuration, pinned Python dependencies, install scripts, and the setup and operations guide, [docs/project-overview.md](docs/project-overview.md). The guide also covers daily checks, maintenance, backups, an incident playbook, and who to contact.

## How it works

Crimson has two parts: a **detection pipeline** that finds the scam sites, and a **crawler** that goes inside them to find where the money goes.

**Detection pipeline.** Every website that switches on HTTPS gets a certificate, and every certificate is published in public Certificate Transparency logs. Crimson watches those logs through a CertStream feed, so it sees new sites within minutes of their creation. That is tens of millions of domains a day, so the pipeline narrows them down in stages. Each stage is cheaper than the next and removes most of what is left:

1. **Name:** keep only domains whose names sound like crypto or investing.
2. **Page content:** after a 12-hour wait to let the site go live, visit it and keep only pages that talk about investing, coins and returns together.
3. **Judgement:** a local language model (Ollama, llama3.2:3b) reads the remaining pages and decides whether each one is an HYIP. Pages it is unsure of go to OpenAI.

A central queue hands the domains out to several worker machines, so many sites are checked in parallel.

**Crawler.** A scam site's home page rarely shows the wallet address that victims pay into. That address appears only once someone has an account and goes to deposit. For each confirmed site, the crawler acts like a new victim: it signs up with a disposable e-mail address, confirms the account, logs in, opens the deposit page for each payment method on offer, and records the wallet address shown. What it sees inside the site also confirms whether the site really is an HYIP.

**Result.** A steady list of live scam sites and the wallets behind them, reported to Scam Busters automatically after each crawl.

## Machines

| Role | Runs | Live VM |
|---|---|---|
| Broker | RabbitMQ; `listen.py` (CertStream feed → `urls`); two `send.py` filters (`urls` → `incubation_queue`, 12 h → `cryptoscams`); the central copy of all results | VM4 |
| Worker | two `recv.py` instances (`cryptoscams` → screening → Ollama/OpenAI → results); Ollama; the daily crawler pass | VM1, VM2, VM3 |

The CertStream feed is an external service, not part of this repository.

## Repository layout

```
broker/                       deployed to the broker's /home/ubuntu/crimson/src
  listen.py                   CertStream feed -> RabbitMQ urls
  send.py                     URL filter: urls -> incubation_queue
  test_pipeline.py            moves 3 incubating domains straight to the workers, for testing
  cron.py                     supervised the old self-hosted CertStream server (not used now)
  crimson-listener-health.sh  restarts the listener when it runs but cannot publish
  utils/                      keyword_utils.py and its word model merged_crypto_words.txt.gz
  rabbitmq/                   rabbitmq.conf and set-policies.sh (queue caps, lazy queues)
  systemd/                    listener, filter and health-check units; RabbitMQ start-timeout drop-in
  requirements.txt
worker/                       deployed to each worker's /home/ubuntu/crimson/src
  recv.py                     the worker: fetch, screen, screenshot + OCR, classify, enrich, sync
  validate.py                 offline HYIP check of OCR text (not used by the services)
  crimson_settings.py         reads addresses and secrets from the VM's settings file
  utils/                      screenshot.py, keyword_utils.py and its word models
  crawler/                    deployed as src/authentication_crawling (the authenticated crawler)
  systemd/                    worker, crawler and Chromium-cleanup units, timer drop-ins,
                              tmpfiles rule, Ollama drop-in
  requirements.txt            worker packages (crawler/requirements.txt adds the crawler's)
deploy/
  install-broker.sh           sets up a broker on a fresh Ubuntu 22.04 VM
  install-worker.sh           sets up a worker on a fresh Ubuntu 22.04 VM
  crimson.env.example         every setting and secret a VM needs (copy to ~/.crimson_env.systemd)
  envfile.py                  reads one value from that file, for the install scripts
docs/
  project-overview.md         the guide: setup, operations, incident playbook, reference (master copy)
  architecture.png, diagram.py  the pipeline diagram and the script that draws it
  build_word.py               builds the private Word copy of the guide from a private values file
  word-template.docx          the Word copy's styles
ops/
  funnel_report.py            per-stage counts and drop reasons for a day, on any VM
tools/                        research and test tools that do not run on the VMs
```

The repository is public, and no address or secret is written in the code. Every VM keeps them in its settings file, `/home/ubuntu/.crimson_env.systemd` (template: `deploy/crimson.env.example`): the broker's address, the CertStream feed, the RabbitMQ account, the OpenAI key, the Mailinator domain and token, the crawler's sign-up passwords, and the Scam Busters form ID, reporter and team. The scripts read them when they start. Keep a private copy of those settings files.

## Rebuilding Crimson

You need four Ubuntu 22.04 VMs (one broker, three workers whose CPUs expose AVX2), an external CertStream feed, an OpenAI API key, a Mailinator Verified Pro account, and the Scam Busters form details. Then, as `ubuntu` on each VM:

```bash
git clone https://github.com/ja963mes/Crimson.git /home/ubuntu/crimson-repo
cp /home/ubuntu/crimson-repo/deploy/crimson.env.example /home/ubuntu/.crimson_env.systemd
chmod 600 /home/ubuntu/.crimson_env.systemd
nano /home/ubuntu/.crimson_env.systemd

# on the broker
bash /home/ubuntu/crimson-repo/deploy/install-broker.sh
# on each worker, with its own instance names and crawler slot
bash /home/ubuntu/crimson-repo/deploy/install-worker.sh --instances "1 1-2" --crawler-time 03:00
```

Then authorize each worker's SSH key on the broker, check each phase, commission the crawler, and enable its timer. [docs/project-overview.md](docs/project-overview.md) walks through all of it and gives every step by hand as well. The install scripts have not yet been run end to end on fresh VMs.

## File reference

### Broker

**`listen.py`** connects to the CertStream WebSocket (`CERTSTREAM_URL`) and publishes each raw certificate-update message to the `urls` queue. It reconnects the feed with backoff, writes `sender-logs/websocket_listener.log`, and logs an hourly message count to `hourly_reports/`. It logs in to RabbitMQ as the local guest account.

**`send.py`** is the URL filter. It consumes `urls`, takes every hostname from `data.leaf_cert.all_domains`, and keeps those whose name matches the crypto keyword rules in `keyword_utils`. Survivors are de-duplicated through a 50,000-entry LRU cache per instance and published to `incubation_queue`, which it declares with a 12-hour message TTL and a dead-letter route into `cryptoscams`. Logs go to `logs/<YYMMDD>/` (`passed_url_filter.txt`, `deduped.txt`, `sent.txt`).

**`utils/keyword_utils.py`** splits a hostname into words with wordninja, using the merged crypto word model (`merged_crypto_words.txt.gz`: Table 11's terms followed by an English word list), and tests the words against the crypto keyword set. It also skips a whitelist of known-good hosts, eight shared hosting platforms, and cPanel service subdomains, none of which has produced an HYIP.

**`rabbitmq/`** holds the broker's `rabbitmq.conf` (listener on all interfaces, 3 GB free-disk limit, 0.6 memory watermark) and `set-policies.sh`, which caps `urls` at 1 GiB and `cryptoscams` at 1,000,000 messages (oldest dropped first) and makes all three queues lazy.

**`crimson-listener-health.sh`**, run every minute by `crimson-listener-health.timer`, restarts the listener when it is running but has lost its RabbitMQ connection or is failing to publish.

### Worker

**`recv.py`** consumes `cryptoscams` one domain at a time and, for each one:

1. fetches the site over HTTPS with curl_cffi impersonating Chrome, and drops it if the cleaned HTML text is under 300 bytes;
2. applies the content filter to the HTML text and title: investment, coin and context words must all be present (an HYIP phrase such as "investment plans" can stand in), and pages marked as another kind of site are excluded;
3. takes a Chromium screenshot and reads it with Tesseract, drops pages with under 300 bytes of OCR text, and applies the content filter again to the OCR and HTML text combined;
4. classifies the OCR text with Ollama (llama3.2:3b, the paper's Appendix B prompt plus HYIP-only additions, confidence from the answer's token probabilities). A local verdict at 81 or above stands; anything else goes to OpenAI (gpt-4o-mini);
5. for a confirmed HYIP (yes, confidence above 80), records the WHOIS creation date, IP information from ip-api.com, IOCs from iocsearcher and the page's JavaScript libraries in `results/<SYSNO>/results.log.<YYMMDD>`, keeps the screenshot in `data/<SYSNO>/check/`, and rsyncs both to the broker's `collected_results/`.

Each domain has a 300-second limit. It takes `SYSNO` (the instance name, used in every output path) and `SCREENNO` as arguments.

**`utils/screenshot.py`** takes the full-page screenshot with headless snap Chromium (`/usr/bin/chromium-browser`, `/usr/bin/chromedriver`), HTTPS only, and makes sure a hung browser is killed.

**`crawler/`** is the authenticated crawler, run once a day by `crimson-crawler.timer`:

- `feeder.py` appends newly confirmed domains from this worker's results to `urls.txt`, de-duplicated against `fed_domains.txt`.
- `crawler_script.py` crawls `urls.txt` with SeleniumBase in a headed Chromium under Xvfb. It signs up (Mailinator for confirmation e-mails, within per-day API budgets), logs in, opens each payment method's deposit page, saves pages and screenshots, and writes `hyip_evidence_<domain>.json`. Its checkpoint is `crawled_urls.txt`.
- `hyip_classifier.py` (with `hyip_features.json`) decides from what the crawler saw whether a site is an HYIP (A) or another kind of scam (B).
- `iocs_searcher.sh` runs iocsearcher over the saved pages; `build_wallets.py` turns its output into `wallets.csv`.
- `submit_scambusters.py` reports each verdict-A site and its wallets to the Scam Busters form and records what it sent in `scambusters_submitted.csv`.
- `other/names.txt` supplies names for sign-up forms.

### Tools

Not deployed: `tools/regression` (fixed-site crawler regression runs), `tools/classifier-check` and `tools/hyip-research` (HYIP classifier evaluation and the feature research behind it), `tools/llm-agent` (an LLM browser agent compared against the crawler), and `tools/eval_prompt.py`.
