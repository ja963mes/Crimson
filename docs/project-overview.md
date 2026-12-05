# Project Overview

_This is the master copy of the Crimson guide. It uses placeholders for addresses and private details; the private Word copy for the supervisors is generated from it with docs/build_word.py._ <!--repo-only-->

Crimson was first built for a research paper written by Muhammad Muzammil, with the sole purpose of “continuously detecting cryptocurrency investment scam websites as they are created in the wild”. Since then, Crimson’s purpose has not changed very much, but its implementation and reporting structure has evolved beyond the intentions of the original research paper. Now Crimson’s modified purpose is to identify a type of cryptocurrency investment scam known as a high-yield investment program (HYIP), with the added goal of reporting these sites to Scam Busters, which is an initiative started by the nonprofit “Intelligence for Good” to reduce the impact of crypto investment scams. This is Crimson’s main purpose, and Scam Busters is the audience it serves.

The original research paper utilized Crimson to study and analyze cryptocurrency investment scams, but much of Crimson’s original workflow involved a mix of automated and manual tasks. The question proposed in this experiment and project was to see if it would be possible to fully automate the entire pipeline such that it was able to identify, explore, analyze, and report any HYIP that it encounters. In answering this question, Crimson has fully achieved automation and successfully runs its pipeline with little oversight.

Though the pipeline has been modified to answer the project’s question, the inputs that enter the pipeline remain the same. Certificate Transparency (CT) logs are the main data source that Crimson analyzes. They are public, append-only cryptographic ledgers that record TLS/SSL certificates issued by Certificate Authorities. When a certificate is logged, its host names become visible to Crimson through the CertStream server it listens to. This lets Crimson report HYIPs, potentially even before they appear in any search engine. Once a CT log entry enters Crimson’s pipeline, a series of steps and operations take place to evaluate the domain and site to see if it is a candidate for reporting. This document is being created with the intention of explaining the entire pipeline in detail such that any individual may read through this document and understand, troubleshoot, operate, and initialize the Crimson pipeline.

## About Crimson

### Contacts and responsibilities

The project owner built and ran Crimson until handing it over. From the handover on, the two supervisors own Crimson and this guide, and decide whether and how it continues with a new student. Names and e-mail addresses are only in the private copy of this guide.

| Role | Contact | Responsibilities |
|---|---|---|
| Project owner, until the handover | <!--p:OWNER-->in the private copy<!--/p--> | Built and ran Crimson. Checked the VMs daily and reported outages. Wrote this guide. |
| Supervisor, owner after the handover | <!--p:PROF-->in the private copy<!--/p--> | Decides whether and how Crimson continues. Owns this guide after the handover. |
| Supervisor and VM administrator, owner after the handover | <!--p:BENNY-->in the private copy<!--/p--> | Creates and resizes the VMs, changes their CPU model, and hard-resets them from the hypervisor. Decides whether a broken VM is repaired or rebuilt. Runs the external CertStream feed. First contact for any outage. Owns this guide after the handover. |
| Operator: whoever runs Crimson day to day | <!--p:OWNER--><!--/p--> | Checks the VMs every day (see Daily health check), e-mails the VM administrator about any outage straight away, keeps this guide and the repository current. |

| Account | Owner | Notes |
|---|---|---|
| GitHub repository ja963mes/Crimson | <!--p:OWNER-->Project owner<!--/p--> | Public. Holds the code, the install scripts, and this guide. |
| OpenAI API key | Stony Brook University (to be confirmed with the supervisors) | The fallback classifier. |
| Mailinator Verified Pro | <!--p:OWNER-->Project owner<!--/p--> | Sign-up e-mails for the crawler. The login is in the private copy. |
| Scam Busters membership | <!--p:OWNER-->Project owner<!--/p--> | Joined through a sign-up form from the supervising professor, then the Scam Busters Discord. The links are in the private copy. |
| External CertStream feed | <!--p:BENNY-->VM administrator<!--/p--> | E-mail the VM administrator if the feed stops. |

Access to the VMs is by SSH key only; the VMs refuse password logins. To give a new operator access, the operator creates a key and sends the public key to the VM administrator, who adds it to /home/ubuntu/.ssh/authorized_keys on each VM. On the broker today, authorized_keys holds <!--p:KEYS-->keys for the supervisors and the project owner<!--/p-->, one key for each of the three workers (labelled crimson and worker_node).

### How Crimson works

![How a certificate becomes a Scam Busters report](architecture.png)

1. Every new TLS certificate is published in Certificate Transparency logs. An external CertStream feed relays them, about 6.3 million certificate messages an hour.

2. On the broker, listen.py puts every message on the RabbitMQ queue urls. Two copies of send.py take the host names out of each certificate, keep the ones whose names sound like crypto or investing (about 2.6 million a day after duplicates are removed), and put them on incubation_queue.

3. RabbitMQ holds each name for 12 hours so new sites have time to go live, then moves it to cryptoscams. That queue is capped at 1,000,000 names. The workers cannot check every name, so the queue stays full and RabbitMQ drops the oldest names.

4. Each worker VM runs two copies of recv.py. Each copy takes one name at a time, fetches the site over HTTPS, and drops pages with too little text or without the wording of an investment scam. Pages that pass are screenshotted and read with OCR, then judged by a local language model (Ollama, llama3.2:3b). Pages the local model is unsure of go to OpenAI. Each copy checks about 70,000 domains a day and confirms about 70 to 110 HYIPs.

5. For a confirmed HYIP, the worker records WHOIS, IP and indicator data with the screenshot and copies them to the broker.

6. Once a day, each worker's crawler visits the sites that worker confirmed. It signs up with a Mailinator address, logs in, opens the deposit pages, and records the wallet addresses shown. It then reports every site it judges an HYIP, with its wallets, to the Scam Busters form.

### Working rules

These rules came out of running Crimson in 2026. Keep to them unless the supervisors decide otherwise.

- Crimson looks for HYIPs only: sites that take deposits for promised regular returns, with an account, investment plans, and a deposit page. Other crypto scams, such as wallet drainers, airdrops, and meme coins, count as no.
- The local model decides. OpenAI only settles the pages the local model is unsure of; do not send the local model's verdicts to OpenAI to double-check them.
- The classifier prompt is Appendix B of the original paper, kept word for word. Changes go in as additions after it.
- Diagnose from evidence. Give a cause only when logs or measurements show it, and say so when the cause is unknown.
- Fix whole classes of crawler failures, not single sites. The crawler should read a page the way a person would, starting with the best-labelled sign-up or deposit control.
- The crawler's verdict-A sites (true positives) and their wallets are reported without waiting for a hand label.
- A site that requires a sponsor or referral code to sign up is skipped. Never guess a code.
- Do not add new wallet address formats. If a site's coin cannot be recorded, try its other payment options. Scam Busters accepts certain cryptocurrency wallets; if they expand that list, add the new formats accordingly.
- If your own internet provider's DNS blocks a scam site while you test from home, note it and move on. Do not work around it with hosts-file entries.
- Any change made on a VM by hand (code, systemd units, /etc settings, RabbitMQ policies, Python packages) goes into the repository too, with addresses and secrets left in the settings file and out of the code, so the repository stays enough to rebuild Crimson.

### Key decisions

How Crimson differs from the original gives the measurements behind each of these.

- External CertStream feed: Crimson first ran its own CertStream server on a worker VM. It moved to an external feed to free the VMs' resources.
- 12-hour incubation: A certificate is often issued before the site has content. Waiting 12 hours gives most sites time to go live.
- Capped queues that drop the oldest names: The feed produces far more candidates than the workers can check. The caps keep the broker's memory and disk bounded, and dropping the oldest names keeps the newest sites flowing.
- Local model first, OpenAI as the fallback: Local verdicts cost nothing. About one classified page in eight goes to OpenAI (8 to 20% per instance per day, November 28–30, 2026).
- Confidence from token probabilities: The models' self-reported confidence was nearly always 90–100, so Crimson scores the probability the model gives its answer. A page is confirmed above 80. A local answer must reach 81, because a yes at exactly 80 would otherwise be filed as a rejection.
- HTTPS only, at least 300 bytes of text, and the content filter before the screenshot: A screenshot is the expensive step. Filtering the page's HTML first was estimated to double throughput: no page in a random sample of 338 readable pages passed the filter, while 93.5% of known HYIPs did.
- Two recv.py copies per worker VM: With four, Ollama ran several times slower and most requests timed out.
- One crawler pass per VM per day, at staggered times. Each pass is limited to 100 sites, 300 a day for the three VMs (raised from 33 on December 5, 2026, against about 359 new sites a day). The three VMs share one Mailinator account and its daily limits; each VM's share is counted on that VM, so passes that run into each other cannot go over them. This number can be adjusted depending on how many API calls the crawlers average. A Mailinator account on the Verified Pro plan allows 120 API calls and 60 message reads a day. Since early December 2026 the account is on the Verified Pro+ plan (m8r_verified_pro_plus), which allows 240 API calls and 120 message reads a day; Crimson keeps to 210 and 90 of them, 70 API calls and 30 read units per VM.

## How Crimson differs from the original

The original Crimson is the one described in the WWW '25 paper, run from January to September 2024, and the code its authors released (github.com/pragseclab/Crimson). This part describes what was changed while running Crimson from October to December 2026, why, what was measured, and what each change did to the pipeline. Section numbers (§) refer to the paper.

### Summary

| Stage | Original | Now |
|---|---|---|
| Certificate feed | Its own CertStream server, about 1 million certificates an hour (§2.1) | An external CertStream feed, about 6.3 million messages an hour |
| Name filter | 36 URL keywords after word splitting (Table 11); about 200,000 names a day passed | The same keywords, with the word splitting and two keyword typos fixed; a 50,000-name repeat check; two filter processes; zero-yield name types skipped |
| Queue | One central queue, 24 workers on 3 servers (§2.1.3) | A 12-hour incubation queue, then cryptoscams capped at 1,000,000 names; 6 workers on 3 VMs |
| Page fetch | HTTP request, keep 2xx–3xx (§2.2) | curl_cffi imitating Chrome, HTTPS only |
| Screening | Screenshot and OCR of every page, then Invest + Coin + Context words (Table 11) | At least 300 bytes of text, then a stricter content filter on the HTML before the screenshot, then screenshot, OCR, at least 300 bytes of OCR text, and the filter again |
| Classifier | Llama3:70b, with GPT-4 for inconclusive answers; any crypto investment scam (§2.3) | llama3.2:3b on CPU, with gpt-4o-mini for uncertain answers; HYIPs only; confidence from token probabilities |
| Crawler | Sign-up, login and deposit page per site; some wallets found by hand (§2.4) | Runs daily on each worker from its own results; SeleniumBase under Xvfb; one pass per payment option; its own HYIP/other-scam classifier |
| Reporting | None: sites were deliberately not reported during the study (Appendix A) | Every site the crawler judges an HYIP is reported to Scam Busters with its wallets, automatically |
| Operation | | systemd units, health checks, queue caps, logging of drop reasons |

### Changes to the detection pipeline

#### Completing the released code

Problem: the released code did not run the pipeline the paper describes. recv.py shipped with empty Invest, Coin and Context word lists and no language-model call; the model ran offline in validate.py. There was no step that fed confirmed sites to the crawler, no automatic wallet search, and the crawler had placeholders for its Mailinator settings.

What was done: the word lists were filled from Table 11, the model call was built into the worker (Phase 4), and feeder.py and the automatic iocsearcher step were added (Phase 6).

#### Keyword filter fixes

Problem: no domain name could match. keyword_utils.py split names into words with wordninja using a word list holding only Table 11's 101 terms. A name that could not be built entirely from those terms was split into single characters, so pensioninvestment became p, e, n, s, i, o, n and so on, and no keyword matched it. Two Table 11 terms were also misspelled: "digial" and "minder".

What was done: the word list became merged_crypto_words.txt.gz, Table 11's terms followed by an English word list, so names split into real words. The typos were corrected to "digital" and "miner".

Result: on October 21, 2026, the one complete day measured that month, about 3.46 million of roughly 201 million names passed (1.7%).

#### Repeat check and two filters

Problem: certificates are reissued and wildcard names repeat, so the same name was queued many times; and one send.py handled about 700 certificates a second against a feed of about 975.

What was done: a 50,000-name cache in each filter drops names published recently, and two filter processes share the urls queue.

Result: on October 21, 1.15 million of the 3.46 million matching names were dropped as repeats. On November 30, 2026, 1.39 million of 3.99 million.

#### Capped queues

Problem: the filters send far more names than the workers can check. Unbounded, cryptoscams grew past 1 million names and used about 1.1 GB of the broker's memory (October 17–18, 2026).

What was done: cryptoscams is capped at 1,000,000 names and urls at 1 GiB, dropping the oldest when full, and all three queues keep their messages on disk (Phase 2, Step 2).

Result: the broker stays within its memory and disk, and the newest names keep flowing. The cap is now the biggest single loss: 96% of the names sent on October 21 and 97% over October were dropped there, and almost nine in ten on November 30. The workers take names at random relative to their type, so what they check is a fair sample (measured November 22).

#### Skipping name types that never produce an HYIP

Experiment (November 22, 2026): the names sent on November 21 were compared with the 948 sites hand-labelled as HYIPs. cPanel service names (webmail, cpanel, autodiscover and others) and eight hosting platforms (such as workers.dev and ondigitalocean.com) made up about 14% of the names sent and none of the HYIPs.

What was done: the keyword filter skips them.

Result: on a sample of 3,000 sent names, 14.0% were dropped and none newly passed; all 948 labelled HYIPs still passed.

#### Fetching like a browser, over HTTPS only

Problem: the requests library's TLS fingerprint is recognised by bot protection even with a browser User-Agent, so blocked sites were filed as unreachable and never checked.

What was done (October 14, 2026): pages are fetched with curl_cffi imitating Chrome. On November 22 plain-HTTP requests were removed; a site that does not answer over HTTPS is unreachable.

How it was tested: 200 domains that VM1 had found unreachable on October 13 were fetched again. Seven (3.5%) that had returned HTTP 403 became readable pages, and none that had worked stopped working.

#### Screenshot and OCR on every page

Problem: until October 9, OCR ran only when a page had under 150 characters of HTML text, and the model judged the HTML text otherwise. That missed pitches drawn by JavaScript or shown in images, which is why the paper used OCR (§2.2).

What was done (October 9, 2026): every reachable page is screenshotted and read with OCR, the filter runs on the OCR and HTML text together, and the model judges the OCR text, as in the paper.

Cost: on VM2 the HTML-only path took a median 0.03 seconds per page and the OCR path 3.2 seconds.

#### A stricter content filter

Experiment (October 8, 2026): prompt variants were scored on 154 hand-labelled pages (67 HYIPs, 87 look-alikes). No prompt made llama3.2:3b or llama3:8b separate HYIPs from look-alikes (AUC 0.39 to 0.54); the prompts only changed how often the model said yes. Keyword markers of an HYIP (deposit limits, plan tiers, referral commissions, a percentage over a period) scored about 0.73.

What was done: on top of Table 11, a page must also show an HYIP phrase or marker and none of a list of exclusion words (token presales, airdrops, parked domains, gambling and others). On November 15 four more exclusions were added: faucets, crypto loans, review-style titles, and known broker domains.

Result: on the labelled pages, 44 HYIPs and 4 look-alikes reached the model; the cost was 23 of 67 HYIPs dropped by the filter, which are logged so their wording can be added. The November 15 exclusions, measured on 1,252 labelled pages, cut the look-alikes that pass from 82.0% to 69.8% while HYIPs passing fell from 89.6% to 88.3%.

#### A minimum amount of text, and filtering before the screenshot

Experiments (November 22, 2026):

- 240 random domains were run through fetch, screenshot and OCR. 14% of the OCR'd pages gave under 100 bytes of text: login panels, directory listings, "coming soon" pages, unrendered JavaScript. HYIP pages are long: across 948 labelled HYIPs the median was 2,793 bytes of OCR text, and 5% had under 228 bytes.
- The content filter was run on the HTML text alone. None of 338 random readable pages passed it, against 644 of 689 labelled HYIPs (93.5%). Pages read and then rejected took 63.5% of the workers' time, 10.5 seconds each, of which the fetch was 1.1 seconds.

What was done (November 22–23): pages with under 300 bytes of HTML text are dropped before the screenshot, the content filter runs on the HTML first and only pages that pass are screenshotted, and pages with under 300 bytes of OCR text are dropped before the model.

Result: with cryptoscams full both times, the six workers checked 84,300 domains and confirmed 96 sites on November 16, 2026, and about 430,000 domains with 508 to 593 confirmed a day on November 28–29. The HTTPS-only change and the skipped name types went live in the same two days, so the gain cannot be split between them. The cost is HYIPs whose pitch exists only in images: 31 of the 45 that failed the HTML filter had no Table 11 word in their HTML.

#### The classifier: HYIPs only, a small local model, and the paper's prompt

Scope (October 6, 2026): a review of the 173 sites confirmed from October 1 to 6 found 63 HYIPs, 86 other sites, 18 unclear and 6 dead; the prompt was asking for any crypto scam. Crimson now looks for HYIPs only.

Model: the paper used Llama3:70b with GPT-4 for inconclusive answers, which scored 88% on 300 labelled sites (§2.3, Table 1). The VMs have no GPU, so Crimson runs llama3.2:3b on the CPU and sends uncertain answers to gpt-4o-mini.

Prompt: an HYIP-only rewrite with worked examples (October 7) made the small model copy the examples: on VM2, 43 of its 50 yes answers were exactly the second example's output, including a bank, a gambling app and trading courses. Its 191 positives were removed and the prompt went back to the paper's Appendix B text, word for word, with HYIP-only additions after it. On the labelled pages that pass the filter, the paper's prompt alone confirmed 1 HYIP and sent 73 of 113 pages to OpenAI; with the additions it confirmed 38 HYIPs and 4 look-alikes and sent 16 of 101.

Confidence: the models' own stated confidence was nearly always 90 to 100, so Crimson scores the probability the model gives its answer. A local answer is used at 81 or above; a page is confirmed above 80.

Result: in October 2026, measured against hand labels, 67% of the local model's yes or no answers were right (849 of 1,274) and 72% of gpt-4o-mini's (270 of 375). In late November about one classified page in eight went to OpenAI.

#### Two recv.py copies per worker VM

Experiment (October 18–20, 2026): the workers went from one recv.py copy per VM to four. Before the change 5 of 214 Ollama requests failed; with four copies, 82 to 152 of about 225 per VM failed at the 90-second limit, and the model's generation speed fell from 7.6–9.3 to 1.0–1.3 tokens a second. The requests were not queueing; the other work on the VM (OCR, Chrome) slowed Ollama down.

What was done: two copies per VM, which is how Crimson runs now.

### Changes to the crawler and reporting

#### A crawler that runs by itself

The paper's crawler signed up, logged in and opened the deposit page, and some wallets were found by hand (§2.4). From October to November 2026 the crawler was rebuilt to run unattended:

- It runs once a day on each worker, on the sites that worker confirmed (feeder.py), in staggered slots that share the Mailinator account's daily limits.
- It drives a full Chromium with SeleniumBase on a virtual display (Xvfb), handles site alerts, simple captchas, e-mail confirmation codes, transaction PINs and profile pages that gate the deposit page, and makes one deposit pass for every payment option a site lists.
- Changes were judged on a fixed set of 37 sites with known outcomes, not on fresh batches. On a batch of 30 sites (October 29–30), fixes took wallet captures from 7 sites to 9, crawler errors from 2 to 0, and no site got worse.

#### The crawler's own HYIP judgement

Research (October 31, 2026): about 127 page features were measured on 925 HYIPs and 216 other scams. The one thing that separates them is the self-service package: an HYIP lets a visitor open an account, pick a plan and deposit on the site, while the other scams hand the visitor off to a form, a phone call or another site, or sell something else.

What was done: hyip_classifier.py judges each crawled site A (HYIP) or B (other scam) from what the crawler saw.

Result: against 419 hand-labelled rows (November 13–14, 2026), 112 of 137 HYIPs were judged A (81.8%) and 171 of 202 other sites B (84.7%), 83.5% overall. The version before November 7 found more HYIPs (90.7%) but judged far fewer other sites correctly (66.2%).

#### Reporting to Scam Busters

The paper's authors did not report the sites they found. Crimson reports them: by hand in batches from October 24, 2026, and since November 18 automatically after every crawler pass, for every site the crawler judges an HYIP, with the wallets found on it. Since November 9 the crawler's verdict is trusted without waiting for a hand label.

### Changes to how Crimson runs

- Every part runs as a systemd service or timer and restarts by itself.
- The listener health check (October 24) restarts the listener when it is running but cannot publish.
- The 300-second limit per domain is enforced and a hung Chrome is killed (October 27); before, one hung page could hold every worker in turn for about 19 minutes each.
- html2text gets a fresh parser for every page (October 16), after one unclosed tag froze a worker.
- Chromium's leftover files are cleaned every 15 minutes, the broker's journal is capped, and RabbitMQ gets four hours to start.
- Since December 1, 2026 every drop is logged with its reason, and ops/funnel_report.py summarises them (Investigating the pipeline).
- Since December 5, 2026 everything Crimson keeps goes to an archive on the broker's 200 GB second disk, and each finished month is packaged there and deleted from the VMs, which hold only the current month (The archive). Screenshots are stored as lossless WebP, checked pixel for pixel. Before this, the copies filled the broker's 31 GB system disk.

## Architecture

### Deployment map and prerequisites

Live verification on November 28, 2026 Eastern time covered all four VMs over SSH. All run Ubuntu 22.04.5 LTS with Python 3.10.12.

The broker James-RabbitMQ (`<BROKER_IP>`) runs RabbitMQ, crimson-listener, and crimson-filter@1 and @2.

Worker VM 1 (`<VM1_IP>`) runs @1 and @1-2. VM 2 (`<VM2_IP>`) runs @2 and @2-2. VM 3 (`<VM3_IP>`) runs @3 and @3-2.

Each worker VM runs Ollama, a Chromium cleanup timer, and one crawler timer.

Use the ubuntu account and /home/ubuntu/crimson on each VM. Allow worker access to the broker on TCP 22 and 5672 within the deployment network. Allow the broker to reach the external CertStream feed on TCP 8080. If the broker gets a new address, set BROKER_IP in each worker’s settings file and restart the worker instances; recv.py and the archive job read it when they start. All deployed Python units use /usr/bin/python3 with dependencies available to ubuntu.

### What you need before you start

Everything Crimson runs is in the GitHub repository ja963mes/Crimson. A rebuild also needs these outside services and accounts, which no repository can hold:

- Four Ubuntu 22.04 VMs with systemd, SSH, and an ubuntu account with sudo. The live broker has 2 vCPUs, 5.9 GB of RAM and a 31 GB disk. Each live worker has 8 vCPUs, 19 GB of RAM and a 58 GB disk, and its virtual CPU must expose avx, avx2, fma and f16c (Phase 4, Step 0).

- The external CertStream feed. The live feed is `ws://<CERTSTREAM_IP>:8080/`. It is not part of Crimson, and the broker only needs network access to it.

- An OpenAI API key with access to gpt-4o-mini, the fallback classifier.

- A Mailinator Verified Pro account, for the crawler’s sign-up confirmation e-mails (Phase 6, Step 3).

- The Scam Busters reporting form ID and the reporter and team names that reports are filed under.

- Network access: workers to the broker on TCP 5672 and 22, the broker to the CertStream feed, and workers to the internet for websites (HTTP and HTTPS), WHOIS (TCP 43), ip-api.com, OpenAI, Mailinator, Google Forms, the Ollama installer and model registry, PyPI, and Ubuntu’s package mirrors.

Keep a private copy of every VM’s settings file in a password manager or other encrypted storage. The repository is public, so it holds no addresses, passwords, or keys: the code reads them from the settings file.

### The repository

The repository keeps the broker’s files under broker/ and the workers’ files under worker/. The VMs run them from /home/ubuntu/crimson/src, the layout the systemd units expect, so the install scripts copy them there from a clone at /home/ubuntu/crimson-repo.

- broker/: listen.py, send.py, utils/keyword_utils.py with its word model merged_crypto_words.txt.gz, the RabbitMQ settings and queue policies in broker/rabbitmq/, the listener health check, and the systemd units in broker/systemd/. cron.py supervised the old self-hosted CertStream server and is not used now.

- worker/: recv.py, crimson_settings.py (every script reads the settings file through it), utils/screenshot.py and utils/keyword_utils.py, the crawler in worker/crawler/ (deployed as src/authentication_crawling), and the systemd units, timer drop-ins, tmpfiles rule, and Ollama drop-in in worker/systemd/.

- deploy/: install-broker.sh and install-worker.sh, the settings template crimson.env.example, and envfile.py, which prints one value from the settings file for the install scripts and shell commands.

- broker/requirements.txt, worker/requirements.txt and worker/crawler/requirements.txt pin the Python packages to the versions on the live VMs, checked on November 29, 2026.

- docs/: this guide (project-overview.md), its architecture diagram and the script that draws it, and build_word.py, which makes the private Word copy.

- ops/: funnel_report.py, the per-stage report that the install scripts copy to each VM (Investigating the pipeline).

- tools/: research and test tools that do not run on the VMs: the regression runner, the classifier checks, the HYIP feature research, and the LLM browser agent.

Each VM’s settings live in /home/ubuntu/.crimson_env.systemd. Copy deploy/crimson.env.example there and fill in the values for that VM’s role. systemd loads the file into every Crimson service, and a script started by hand reads it through crimson_settings.py. No address or secret is written in the code: the broker address, the CertStream address, the Mailinator settings and sign-up passwords, and the Scam Busters form details all come from this file.

The live VMs were not built from this repository. The broker runs copied files with no Git checkout, and the workers are clones of the original pragseclab/Crimson repository at commit b040e2d with the changes made in place. The repository was rebuilt from them, so it matches what they run. Do not copy environment files, SSH keys, inbox credentials, or research results from the live VMs.

### Creating the settings file

Every Crimson VM keeps its settings and secrets in one file, /home/ubuntu/.crimson_env.systemd. These are Crimson's environment variables. systemd reads the file every time it starts a Crimson service and hands each line to the program as an environment variable. A script started by hand from a shell does not get those variables, so it reads the same file through crimson_settings.py. The file is the only place Crimson keeps addresses and passwords; the code holds none. A service only sees a change after it restarts; the crawler and the archive job read the file on every run.

1. Log in to the VM as ubuntu and make the file from the repository's template, readable only by you:

```
cp /home/ubuntu/crimson-repo/deploy/crimson.env.example /home/ubuntu/.crimson_env.systemd
chmod 600 /home/ubuntu/.crimson_env.systemd
```

2. Open it in nano:

```
nano /home/ubuntu/.crimson_env.systemd
```

Move with the arrow keys and type after the = sign of each line you need. Save with Ctrl+O, then Enter. Leave nano with Ctrl+X.

3. Fill in the values for that VM's role. The broker needs the three values marked broker or all. A worker needs all the others. A value you leave empty makes the install script print a warning, and the step that needs it will not work until you fill it in.

| Setting | VMs | Where the value comes from |
|---|---|---|
| RABBITMQ_USER | all | A name you choose, the same on every VM. The live account is crimson. |
| RABBITMQ_PASS | all | A password you choose, the same on every VM. openssl rand -hex 24 makes a suitable one. |
| CERTSTREAM_URL | broker | The external feed's address, from the VM administrator, who runs it. The live feed is `ws://<CERTSTREAM_IP>:8080/`. |
| BROKER_IP | workers | The broker's address. On the broker, hostname -I prints it. |
| OPENAI_API_KEY | workers | An API key from the supervisors, or from the OpenAI account's API keys page. |
| OPENAI_MODEL | workers | gpt-4o-mini unless the supervisors choose another model. |
| MAILINATOR_DOMAIN, MAILINATOR_API_KEY | workers | The Mailinator account's Team Settings page (Phase 6, Step 3). |
| CRAWLER_PASSWORD, CRAWLER_PASSWORD_ALT, CRAWLER_SECOND_SECRET | workers | Passwords you choose for the crawler's sign-ups. The alternative must be 8 to 12 letters and digits with an upper-case letter and a digit. The second secret must differ from the password. |
| SCAMBUSTERS_FORM_ID | workers | The ID in the Scam Busters reporting form's link, `docs.google.com/forms/d/e/<ID>/viewform`. The supervisors have the link. |
| SCAMBUSTERS_REPORTER, SCAMBUSTERS_TEAM | workers | The reporter and team names your reports are filed under, agreed with the supervisors and Scam Busters. |

The file's rules:

- One setting per line, written NAME=value, with no spaces around the = sign.
- Comments go on their own line, starting with #. A # after a value becomes part of the value.
- Put a value in double quotes if it contains spaces. Quotes and backslashes inside a value are not supported.

A finished worker file looks like this, with made-up values:

```
RABBITMQ_USER=crimson
RABBITMQ_PASS=4f1c9e0b7a2d6c8e3b5a9d1f0e2c4b6a8d0f1e3c5a7b9d1f
BROKER_IP=10.0.0.4
OPENAI_API_KEY=sk-proj-...
OPENAI_MODEL=gpt-4o-mini
MAILINATOR_DOMAIN=your-team.testinator.email
MAILINATOR_API_KEY=0123456789abcdef0123456789abcdef
CRAWLER_PASSWORD=Long-and-unusual-2026
CRAWLER_PASSWORD_ALT=Plain2026Pw
CRAWLER_SECOND_SECRET=Another-one-77
SCAMBUSTERS_FORM_ID=your-form-id
SCAMBUSTERS_REPORTER=your-reporter-name
SCAMBUSTERS_TEAM=your-team-name
```

4. Check the file without printing the secrets. Every setting the VM's role needs should say set, and the file should be -rw------- and owned by ubuntu. Settings the VM's role does not use can stay EMPTY: a broker does not need BROKER_IP, and a worker does not need CERTSTREAM_URL.

```
awk -F= '/^[A-Z_]+=/{print $1, (length($2) ? "set" : "EMPTY")}' \
  /home/ubuntu/.crimson_env.systemd
ls -l /home/ubuntu/.crimson_env.systemd
# Print one value exactly as the scripts will read it, e.g. on a worker:
python3 /home/ubuntu/crimson-repo/deploy/envfile.py get /home/ubuntu/.crimson_env.systemd \
  BROKER_IP
```

5. After changing a value, restart the services that use it (Everyday tasks, Change a secret). To see which settings a running service actually received, without their values:

```
sudo cat /proc/$(systemctl show -p MainPID --value crimson-worker@1.service)/environ | tr \
  '\0' '\n' | cut -d= -f1
```

Keep a copy of every VM's finished file in a password manager or other private storage. A rebuild needs them, and they must never go into the repository.

### Rebuild from scratch

These steps rebuild Crimson on new VMs. Each install script does the setup work of its phases. The phase sections below explain each step, give the same commands to run by hand, and say how to check and troubleshoot it. The install scripts have not yet been run end to end on fresh VMs, so verify each phase as you go.

1. Provision the four VMs and the network access listed above. Check the workers’ CPU flags first (Phase 4, Step 0).

2. On the broker, as ubuntu, clone the repository, create the settings file (Creating the settings file), and run the broker install script (Installing with the scripts). It sets up Phases 1 and 2 and starts the listener and both filters.

```
sudo apt update && sudo apt install -y git
git clone https://github.com/ja963mes/Crimson.git /home/ubuntu/crimson-repo
cp /home/ubuntu/crimson-repo/deploy/crimson.env.example /home/ubuntu/.crimson_env.systemd
chmod 600 /home/ubuntu/.crimson_env.systemd
nano /home/ubuntu/.crimson_env.systemd
bash /home/ubuntu/crimson-repo/deploy/install-broker.sh 2>&1 | tee /home/ubuntu/install-broker.log
```

3. On each worker, as ubuntu, clone the repository, create the settings file with the same RabbitMQ account and the broker’s address, and run the worker install script (Installing with the scripts). Give every worker instance its own name, and give each VM its own crawler slot. The live layout is shown below. The script sets up Phases 3 to 6, starts the workers, and installs the crawler timer without enabling it.

```
sudo apt update && sudo apt install -y git
git clone https://github.com/ja963mes/Crimson.git /home/ubuntu/crimson-repo
cp /home/ubuntu/crimson-repo/deploy/crimson.env.example /home/ubuntu/.crimson_env.systemd
chmod 600 /home/ubuntu/.crimson_env.systemd
nano /home/ubuntu/.crimson_env.systemd
# VM 1. VM 2 uses --instances "2 2-2" --crawler-time 08:00 --package-day 3,
# VM 3 "3 3-2", 11:00 and 4.
bash /home/ubuntu/crimson-repo/deploy/install-worker.sh \
  --instances "1 1-2" --crawler-time 03:00 --package-day 2 \
  2>&1 | tee /home/ubuntu/install-worker.log
```

4. Each worker install prints its SSH public key. Add every key to /home/ubuntu/.ssh/authorized_keys on the broker, then connect once from each worker and check the broker’s host key (Phase 5, Step 3). Until a worker’s key is added, its confirmed results stay on the worker; the next confirmation after that copies the whole results and evidence folders.

5. Check Phases 3 to 5 with the steps below. To skip the 12-hour incubation for a first test, use test_pipeline.py on the broker (Phase 3, Step 5). Its default run moves the oldest incubating names, which on a new broker are usually not live yet, so it mostly proves the queue path; send a known live domain with --domain to test the later stages.

6. Commission the crawler with an authorized test site (Phase 6), then enable each VM’s crawler timer.

7. Record the repository commit each VM was installed from. Both install scripts print it when they finish. Re-running a script updates the deployed copies and restarts the services that use them. It leaves queues, results, logs, and the crawler’s progress files alone.

Rebuilt VMs start with no history. Results, logs, screenshots, and the crawler’s records are not in the repository; they are in the archive on the broker’s second disk (see “The archive”). If that disk survived, attach it to the new broker and mount it as Phase 5, Step 1 describes. If you have a backup of the archive or of a worker’s scambusters_submitted.csv (the archive keeps a copy of it in crawler/`<host>`/), restore it before the crawler’s first pass so sites that were already reported are not sent again.

### Installing with the scripts

deploy/install-broker.sh and deploy/install-worker.sh do the setup work of the phases below in one run on a fresh VM. Use them for a rebuild; use the phase sections to understand what they did, to check each part, and to repair one part by hand.

Before running either script:

- The VM runs Ubuntu 22.04 with systemd, and you are logged in as ubuntu, which can use sudo.
- The VM can reach the internet: the scripts download Ubuntu packages, Python packages, and on a worker the Chromium snap, Ollama, and its 2 GB model.
- The repository is cloned to /home/ubuntu/crimson-repo, and the settings file is filled in (Creating the settings file).
- On a worker: the broker is already installed, and the worker can reach it on TCP 5672 and 22.

Install the broker first, then each worker. Keep a copy of the output; it is the first thing to read if something goes wrong:

```
cd /home/ubuntu/crimson-repo
git pull
bash deploy/install-broker.sh 2>&1 | tee /home/ubuntu/install-broker.log
```

```
cd /home/ubuntu/crimson-repo
git pull
bash deploy/install-worker.sh --instances "1 1-2" \
  --crawler-time 03:00 --package-day 2 \
  2>&1 | tee /home/ubuntu/install-worker.log
```

| install-worker.sh option | Meaning |
|---|---|
| --instances "A B" | The recv.py instances to run on this VM. Each name must be unique across all VMs; it names the instance's log and result folders. The live VMs use "1 1-2", "2 2-2" and "3 3-2". Two per VM; four made Ollama time out. |
| --crawler-time HH:MM | The VM's daily crawler slot, in UTC. Give each VM its own slot (the live VMs use 03:00, 08:00 and 11:00) so their passes never share the Mailinator account at once. |
| --package-day N | The day of the month, 2 to 28, from which the VM's archive job packages the month before (default 2). Give each VM its own day (the live VMs use 2, 3 and 4) so the broker receives and checks one worker's packages a day: on December 5, 2026, three workers' packages arriving at once let urls grow from 33,000 to its 1 GiB limit. Written as a drop-in, crimson-archive.service.d/package-day.conf. |
| --no-browser | Skip Chromium. Only for test containers, which cannot run snaps. |
| --no-ollama | Skip Ollama and the model. Only for tests. |

What each script does, in order, with the section that explains each step:

| install-broker.sh | Section |
|---|---|
| Checks the settings file; installs RabbitMQ, Python, rsync and git | Phase 1, Step 1 |
| Copies the broker's files to /home/ubuntu/crimson/src | Phase 1, Step 1 |
| Installs the pinned Python packages and runs the keyword filter test | Phase 1, Step 1; Phase 2, Step 1 |
| Caps the systemd journal; installs rabbitmq.conf and the start-timeout drop-in; restarts RabbitMQ | Phase 1, Step 1 |
| Creates the RabbitMQ account and sets the queue policies | Phase 2, Step 2 |
| Installs and starts the filters, the listener, and the listener health check | Phase 1, Steps 2–3; Phase 2, Step 3 |
| Prints the services, the queues and the listener's log | Phase 1, Step 3 |

| install-worker.sh | Section |
|---|---|
| Checks the settings file and the CPU flags | Phase 4, Step 0 |
| Installs Python, Tesseract, Xvfb, rsync, git, and (unless --no-browser) the Chromium snap | Phase 3, Steps 1–2 |
| Copies the worker's files to /home/ubuntu/crimson/src | Phase 3, Step 1 |
| Installs the pinned Python packages and checks the imports | Phase 3, Step 1; Phase 6, Step 1 |
| Installs Ollama 0.31.1 and its drop-in, pulls llama3.2:3b, and tests the chat endpoint (unless --no-ollama) | Phase 4, Step 1 |
| Creates the SSH key for sending results to the broker | Phase 5, Step 3 |
| Installs the units; starts the Chromium cleanup timer and the worker instances; installs the crawler timer for the slot but does not enable it | Phase 3, Steps 2 and 4; Phase 6, Step 5 |
| Prints the services, the workers' journals, and the next steps | |

A successful run ends with "Broker installed from <commit>" or "Worker installed from <commit>, instances: ..." and a short list of next steps. The worker's next steps include its SSH public key, which has to be added on the broker (Phase 5, Step 3), and the command that enables the crawler timer once the crawler is commissioned (Phase 6).

If a script stops early, it stopped at the first command that failed; the last lines of its output name it, after an ERROR: line when the script itself caught the problem. Common causes are an empty setting, no internet access, and a package mirror or the Ollama download being briefly unavailable. Fix the cause and run the same command again. Both scripts are safe to re-run: they overwrite the deployed copies of the repository's files and restart the services that use them, and they leave the queues, results, logs and the crawler's progress files alone. install-worker.sh restarts both worker instances, and Ollama only when its drop-in changed. install-broker.sh restarts RabbitMQ only when rabbitmq.conf or its drop-in changed. When it does, every connection drops: the filters and the listener restart with RabbitMQ, and each worker's service restarts once and reconnects by itself within a minute. Check the workers afterwards with the Daily health check. Re-running is also how you update a VM after a change in the repository: git pull, then run the script again.

To see which commit a VM was installed from, read the last lines of its install log, or compare the deployed files with the repository:

```
tail -n 12 /home/ubuntu/install-worker.log
git -C /home/ubuntu/crimson-repo log -1 --format='%h %ad %s' --date=short
```

### Phase 1 Certificate Ingestion

Let’s start from the beginning of the pipeline. Certificate ingestion is Crimson’s first contact with new domains. Originally, Crimson hosted its own CertStream server on one of its virtual machines (VMs), but the team switched to an external CertStream server to ease the resource constraints on Crimson’s VMs. To begin certificate ingestion, follow these instructions.

deploy/install-broker.sh does Steps 1 to 3 of this phase and all of Phase 2 in one run. The steps below are the same work by hand. Use them to understand, check, or repair a broker.

#### Step 1 Prepare the broker VM

Use an Ubuntu VM with systemd, SSH access, and an ubuntu account. As ubuntu, install the system packages, clone the repository, and record the commit you deployed.

```
sudo apt update
sudo apt install -y rabbitmq-server python3 python3-pip python3-tz rsync git
git clone https://github.com/ja963mes/Crimson.git /home/ubuntu/crimson-repo
git -C /home/ubuntu/crimson-repo rev-parse --short HEAD
```

Create the settings file from the repository’s template and fill in the broker’s values: RABBITMQ_USER, RABBITMQ_PASS, and CERTSTREAM_URL. The live feed is `ws://<CERTSTREAM_IP>:8080/`. The endpoint must emit full CertStream certificate updates containing data.leaf_cert.all_domains.

```
cp /home/ubuntu/crimson-repo/deploy/crimson.env.example /home/ubuntu/.crimson_env.systemd
chmod 600 /home/ubuntu/.crimson_env.systemd
nano /home/ubuntu/.crimson_env.systemd
```

Copy the broker files into the layout the units expect and install the pinned Python packages as ubuntu so the units can import them with /usr/bin/python3. The word model merged_crypto_words.txt.gz is in the repository next to keyword_utils.py.

```
cd /home/ubuntu/crimson-repo
mkdir -p /home/ubuntu/crimson/src/utils   # the archive disk: Phase 5, Step 1
install -m 0644 broker/listen.py broker/send.py broker/test_pipeline.py broker/cron.py \
  broker/archive_broker.py ops/funnel_report.py \
  /home/ubuntu/crimson/src/
install -m 0644 broker/utils/keyword_utils.py broker/utils/merged_crypto_words.txt.gz \
  /home/ubuntu/crimson/src/utils/
/usr/bin/python3 -m pip install --user -r broker/requirements.txt
/usr/bin/python3 -c "import pika, websocket"
```

Apply the live broker’s RabbitMQ settings. broker/rabbitmq/rabbitmq.conf accepts AMQP connections on all interfaces so the workers can reach port 5672, raises the free-disk limit to 3 GB, and lets RabbitMQ use 60% of memory before it blocks publishers. The crimson-start-timeout.conf drop-in gives the rabbitmq-server service up to four hours to start, which matters when RabbitMQ has to recover large queues.

```
cd /home/ubuntu/crimson-repo
sudo install -m 0644 broker/rabbitmq/rabbitmq.conf /etc/rabbitmq/rabbitmq.conf
sudo install -D -m 0644 \
  broker/systemd/rabbitmq-server.service.d/crimson-start-timeout.conf \
  /etc/systemd/system/rabbitmq-server.service.d/crimson-start-timeout.conf
sudo systemctl daemon-reload
sudo systemctl enable rabbitmq-server
sudo systemctl restart rabbitmq-server
sudo rabbitmq-diagnostics -q environment | \
  grep -E 'disk_free_limit|vm_memory_high_watermark,'
```

Cap the systemd journal at 200 MB, as on the live broker, so service logs cannot fill the disk.

```
cd /home/ubuntu/crimson-repo
sudo install -D -m 0644 broker/systemd/journald.conf.d/crimson-size.conf \
  /etc/systemd/journald.conf.d/crimson-size.conf
sudo systemctl restart systemd-journald
```

The stock listener uses Pika’s default RabbitMQ login over loopback and declares the durable urls queue itself. On a standard fresh RabbitMQ installation, that is the local guest account, which RabbitMQ accepts only from the same machine. Keep it. If your VM image disables that account, configure explicit listener credentials in listen.py before starting the service.

#### Step 2 Install the listener and its health check

Run these commands on the broker. listen.py takes the feed’s address from CERTSTREAM_URL in the settings file, which the unit loads; if the value is missing, it stops with a message naming the setting. The last command prints the address it will use.

```
cd /home/ubuntu/crimson-repo
sudo install -m 0644 broker/systemd/crimson-listener.service \
  broker/systemd/crimson-listener-health.service \
  broker/systemd/crimson-listener-health.timer /etc/systemd/system/
sudo install -m 0755 broker/crimson-listener-health.sh \
  /usr/local/bin/crimson-listener-health.sh
python3 deploy/envfile.py get /home/ubuntu/.crimson_env.systemd CERTSTREAM_URL
```

The broker needs outbound access to the feed’s address and port. The health check runs every minute and restarts the listener when it is running but cannot publish to RabbitMQ. The self-hosted CertStream server and its cron.py supervisor are outside this bring-up. If you set an override with sudo systemctl edit crimson-listener.service, restart the service to load it.

#### Step 3 Start it and prove that it works

```
sudo systemctl daemon-reload
sudo systemctl enable --now crimson-listener.service crimson-listener-health.timer
systemctl status crimson-listener.service crimson-listener-health.timer --no-pager
cd /home/ubuntu/crimson/src
tail -n 30 sender-logs/websocket_listener.log
sudo rabbitmqctl list_queues name messages_ready messages_unacknowledged consumers
```

Look for RabbitMQ Connection established followed by WebSocket connection opened in sender-logs/websocket_listener.log. Then check urls twice, a few seconds apart. With the external feed active and Phase 2 still stopped, the ready count should rise and the consumer count should be zero. That proves the listener is delivering frames to RabbitMQ. A live feed can fill the queue quickly without consumers, so stop the listener after this smoke test if you’re pausing between phases. sudo systemctl stop crimson-listener.service stops the current process and leaves the service enabled at boot. The install script starts the filters before the listener, so it skips this pause. After the script, expect instead: urls with 2 consumers and close to 0 ready, and incubation_queue growing.

#### Step 4 Know where to look when it stalls

- The listener service fails to start or keeps restarting. Signs: systemctl status shows activating or failed, and the restart count climbs. Look at the last error and the settings the unit actually uses:

```
sudo journalctl -u crimson-listener.service -n 50 --no-pager
systemctl show crimson-listener.service -p NRestarts -p ActiveState -p ExecMainStatus
systemctl cat crimson-listener.service
ls -l /home/ubuntu/.crimson_env.systemd /home/ubuntu/crimson/src/listen.py
```

- The listener cannot reach RabbitMQ. Signs: the journal or sender-logs/websocket_listener.log shows connection errors, and the listener never logs "RabbitMQ Connection established". The listener connects to RabbitMQ before it opens the feed, so check RabbitMQ first:

```
systemctl status rabbitmq-server --no-pager
sudo rabbitmq-diagnostics -q status | head -20
grep -iE 'error|closed|refused' \
  /home/ubuntu/crimson/src/sender-logs/websocket_listener.log | tail -n 20
```

- The listener runs but nothing arrives from the feed. Signs: the hourly report falls toward zero and the listener has no open connection to the feed (October 24, 2026). Check both, then restart it:

```
tail -n 5 /home/ubuntu/crimson/src/hourly_reports/hourly_report.log
sudo ss -tnp | grep "pid=$(systemctl show -p MainPID --value crimson-listener.service),"
tail -n 20 /home/ubuntu/crimson/src/sender-logs/websocket_listener.log
sudo systemctl restart crimson-listener.service
```

The ss line should show a connection to port 5672 (RabbitMQ) and one to the feed's port 8080. A pair of 127.0.0.1 lines may also appear; they are local to the listener's libraries and normal. If the feed connection never comes back after a restart, the feed itself may be down; e-mail the VM administrator.

- The disk alarm. From November 27, 2026, the broker’s root filesystem was 95–97% full, leaving less free space than the 3 GB limit in rabbitmq.conf. RabbitMQ raised its disk alarm and blocked every publisher. Signs: the listener and its watchdog stayed active, but the hourly count fell to zero and urls stopped moving. The alarm was gone on November 29 after space was freed (68% used). On the live broker, the largest directories were collected_results/data and src/logs. Since December 2026 both are archived on the broker's second disk instead (see “The archive”).

```
df -h / /var/lib/rabbitmq
sudo rabbitmq-diagnostics -q alarms
sudo rabbitmqctl list_queues name messages_ready messages_unacknowledged consumers
sudo du -sh /home/ubuntu/crimson/* /home/ubuntu/crimson/src/* /var/lib/rabbitmq \
  /var/log/journal 2>/dev/null | sort -h | tail
```

### Phase 2 Domain Filtering and Incubation

Phase 2 runs on the same Ubuntu broker VM as Phase 1. It takes raw CertStream messages from the RabbitMQ queue urls, extracts and filters their hostnames, and publishes qualifying candidates to incubation_queue. RabbitMQ holds each candidate for 12 hours, then routes it to cryptoscams, where Phase 3 picks it up. deploy/install-broker.sh does Steps 1 to 3 of this phase.

#### Step 1 Check the filter dependencies

The filter uses pika, pytz, wordninja, tldextract, and beautifulsoup4, which broker/requirements.txt installed in Phase 1, and the word model at src/utils/merged_crypto_words.txt.gz.

```
cd /home/ubuntu/crimson/src
test -s utils/merged_crypto_words.txt.gz
/usr/bin/python3 - <<'PY'
import pika, pytz, utils.keyword_utils as k
print(k.match_domain_name_with_keywords('globalcrypto.com'),
      k.match_domain_name_with_keywords('x.sadbirds.aws.dev'))
PY
```

The last command should print True False. It checks that the filter can load its dependencies and word model, match a crypto-related hostname, and exclude a whitelisted example.

#### Step 2 Create the RabbitMQ account and queue policies

Phase 1 connects to RabbitMQ locally using Pika’s default login. Phase 2 and the workers log in with RABBITMQ_USER and RABBITMQ_PASS from the settings file. Create that account on the broker and grant it permissions on the / virtual host. RabbitMQ 3.9.27, the live version, takes the password as a command argument, so these commands read it from the settings file instead of the command line. The live broker’s account is named crimson.

```
cd /home/ubuntu/crimson-repo
RMQ_USER=$(python3 deploy/envfile.py get /home/ubuntu/.crimson_env.systemd RABBITMQ_USER)
RMQ_PASS=$(python3 deploy/envfile.py get /home/ubuntu/.crimson_env.systemd RABBITMQ_PASS)
sudo rabbitmqctl add_user "$RMQ_USER" "$RMQ_PASS"
sudo rabbitmqctl set_permissions -p / "$RMQ_USER" '.*' '.*' '.*'
unset RMQ_PASS
```

Add the live broker’s queue policies with broker/rabbitmq/set-policies.sh. urls is capped at 1 GiB and cryptoscams at 1,000,000 messages, and a full queue drops its oldest messages. All three queues are lazy, so RabbitMQ keeps their messages on disk instead of in memory. Policies can be set before the queues exist and apply when the queues are created.

```
sudo bash /home/ubuntu/crimson-repo/broker/rabbitmq/set-policies.sh
```

#### Step 3 Install and start both filter instances

The current deployment runs two copies of send.py, crimson-filter@1 and crimson-filter@2. RabbitMQ distributes messages from urls between them. Install the systemd template, which uses /usr/bin/python3, and start both instances.

```
cd /home/ubuntu/crimson-repo
sudo install -m 0644 broker/systemd/crimson-filter@.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now crimson-filter@1.service crimson-filter@2.service
systemctl status crimson-filter@1.service crimson-filter@2.service --no-pager
sudo rabbitmqctl list_queues name messages_ready messages_unacknowledged consumers
```

Look for two consumers on urls and for the incubation_queue and cryptoscams queues to exist. If you stopped the listener after the Phase 1 smoke test, start it again once the filters are ready.

```
sudo systemctl start crimson-listener.service
```

Let send.py create incubation_queue. It declares the 12-hour message TTL and the routing rule that moves expired messages to cryptoscams. A queue created with different arguments can cause the filters to fail at startup. incubation_queue normally shows zero consumers because RabbitMQ handles the transfer.

#### Step 4 Trace a candidate through the filter

1. send.py reads a JSON frame from urls. It skips heartbeat frames and processes certificate updates.

2. It extracts data.leaf_cert.all_domains, lowercases each hostname, and strips a leading wildcard prefix.

3. It checks the hostname against the crypto keyword rules and whitelist.

4. It suppresses recently seen matches using a 50,000-entry cache per filter instance. A hostname can still pass through both instances because the caches are independent.

5. It publishes the qualifying hostname to incubation_queue. After 12 hours, RabbitMQ routes the hostname to cryptoscams.

The handoff changes the message format. urls carries a full CertStream event. incubation_queue and cryptoscams carry individual hostnames.

#### Step 5 Verify the handoff and troubleshoot

```
cd /home/ubuntu/crimson/src
tail -n 30 sender-logs/send.log
ls -lt logs
sudo journalctl -u crimson-filter@1.service -u crimson-filter@2.service \
  -n 50 --no-pager
sudo rabbitmqctl list_queues name messages_ready messages_unacknowledged consumers
```

send.log only records errors, so an empty send.log is normal on a healthy broker. Under `logs/<YYMMDD>/`, passed_url_filter.txt records hostname matches, deduped.txt records matches suppressed by the cache, and sent.txt records publish calls that returned successfully. filter_counts.txt gets its first line 10 minutes after the filters start, and one line per filter every 10 minutes after that; a filter also writes a shorter line when it stops (a restart or an install re-run), so no counts are lost. Compare sent.txt with the RabbitMQ queue counts to confirm the handoff.

- urls has fewer than two consumers. Signs: list_queues shows 0 or 1 consumer on urls, and a filter's restart count climbs. The journal says why: missing credentials (KeyError: 'RABBITMQ_USER'), a refused login (ACCESS_REFUSED), a missing package, or a queue declared with different arguments (PRECONDITION_FAILED).

```
systemctl show crimson-filter@1.service crimson-filter@2.service -p Id -p ActiveState -p \
  NRestarts
sudo journalctl -u crimson-filter@1.service -u crimson-filter@2.service -n 50 --no-pager \
  | grep -iE 'error|exception|refused|precondition'
```

- urls keeps growing with both filters attached. Signs: two list_queues samples a minute apart show the ready count rising, and the newest lines of sent.txt stop advancing. A running service with an attached consumer can still be stalled. During the November 27–29 disk alarm, urls held at about 10,000 ready and 200 unacknowledged with two consumers, because both filters were blocked while publishing, and they restarted about every 30 minutes with PRECONDITION_FAILED. Check the alarm first:

```
sudo rabbitmq-diagnostics -q alarms
sudo rabbitmqctl list_queues -q name messages_ready messages_unacknowledged consumers; \
  sleep 60
sudo rabbitmqctl list_queues -q name messages_ready messages_unacknowledged consumers
d=$(TZ=America/New_York date +%y%m%d); tail -n 2 /home/ubuntu/crimson/src/logs/$d/sent.txt
grep -c PRECONDITION_FAILED <(sudo journalctl -u 'crimson-filter@*' --since today \
  --no-pager)
```

- urls drains but incubation_queue stays empty. Signs: sent.txt stops growing while urls is consumed. Heartbeats, names that fail the keyword filter and recent duplicates are all consumed without producing a candidate. The filters' counts show which (filter_counts.txt, written every 10 minutes since December 1, 2026):

```
d=$(TZ=America/New_York date +%y%m%d); cd /home/ubuntu/crimson/src/logs/$d
tail -n 4 filter_counts.txt
wc -l passed_url_filter.txt deduped.txt sent.txt
```

If names is large but passed is zero, the keyword filter has stopped matching; check that utils/merged_crypto_words.txt.gz is present and run the keyword test in Step 1.

- cryptoscams stays empty during the first 12 hours. That is expected on a clean start. Phase 2’s immediate acceptance check is that qualifying hostnames reach incubation_queue. Once the first candidates age out, verify that they appear in cryptoscams.

Phase 2 is ready for handoff when the two filters are consuming urls, qualifying hostnames are entering incubation_queue, and RabbitMQ releases them to cryptoscams after the configured delay.

### Phase 3 Page Collection and Content Screening

Phase 3 runs on the Ubuntu worker VMs. It takes one hostname at a time from the broker’s cryptoscams queue and fetches the site over HTTPS. It screens cleaned HTML before capturing a screenshot. Pages that pass both screening steps go to the classifier.

In the current Crimson deployment, recv.py runs both screening and classification in the same systemd service. There is no separate Phase 3 service or queue between them. deploy/install-worker.sh sets up Phases 3 to 6 on a worker in one run. The steps below are the same work by hand.

#### Step 1 Prepare a worker VM

Start with one Ubuntu VM with systemd, SSH access, and an ubuntu account. Run these commands on the worker VM as ubuntu. Install the system packages, clone the repository, and record the commit you deployed.

```
sudo apt update
sudo apt install -y git python3 python3-pip python3-tz curl rsync openssh-client zstd \
  tesseract-ocr tesseract-ocr-eng xvfb
git clone https://github.com/ja963mes/Crimson.git /home/ubuntu/crimson-repo
git -C /home/ubuntu/crimson-repo rev-parse --short HEAD
```

Create the settings file from the template and fill in the settings marked all and workers in Creating the settings file (the template's "Every VM" and "Workers" sections). RABBITMQ_USER and RABBITMQ_PASS must match the broker. BROKER_IP is the broker’s address; the live broker is `<BROKER_IP>`. The other values are for Phases 4 and 6.

```
cp /home/ubuntu/crimson-repo/deploy/crimson.env.example /home/ubuntu/.crimson_env.systemd
chmod 600 /home/ubuntu/.crimson_env.systemd
nano /home/ubuntu/.crimson_env.systemd
```

Copy the worker files into the layout the units expect. The repository’s worker/crawler folder becomes src/authentication_crawling, which Phase 6 uses. Nothing is filled in: the scripts read the broker’s address and every secret from the settings file through crimson_settings.py when they start. The last command checks that they can read BROKER_IP.

```
cd /home/ubuntu/crimson-repo
SRC=/home/ubuntu/crimson/src
mkdir -p $SRC/utils $SRC/authentication_crawling
install -m 0644 worker/recv.py worker/validate.py worker/crimson_archive.py \
  worker/crimson_settings.py ops/funnel_report.py $SRC/
install -m 0644 worker/utils/keyword_utils.py worker/utils/screenshot.py \
  worker/utils/merged_crypto_words.txt.gz worker/utils/improved_crypto_words.txt \
  $SRC/utils/
cp -r worker/crawler/. $SRC/authentication_crawling/
cd $SRC
python3 -c "import crimson_settings as s; print(s.setting('BROKER_IP', required=True))"
```

Install the Python packages the live workers run, for both the worker and the crawler.

```
cd /home/ubuntu/crimson-repo
/usr/bin/python3 -m pip install --user -r worker/requirements.txt \
  -r worker/crawler/requirements.txt
/usr/bin/python3 -m pip check
```

worker/requirements.txt covers Pika for RabbitMQ, curl_cffi for HTTP fetching, Beautiful Soup and html2text for HTML parsing, Selenium, Pillow, and pytesseract for screenshot OCR, python-whois and iocsearcher for enrichment, openai for the fallback classifier, and wordninja and tldextract for utils/keyword_utils.py, which recv.py imports. pytz comes from the python3-tz system package, and the Tesseract system package supplies the executable that pytesseract calls. Do not install the package named whois. It provides the same whois module as python-whois, and recv.py calls python-whois’s whois.whois(). VMs 2 and 3 have both installed, and python-whois is currently the copy in place. On the live workers, pip check reports that pygobject requires pycairo. That comes from Ubuntu’s own Python packages and does not affect Crimson.

#### Step 2 Install and test Chromium and OCR

The current screenshot helper expects /usr/bin/chromium-browser and /usr/bin/chromedriver. On Ubuntu 22.04 these packages are wrappers that install the Chromium snap. Install them and check both paths.

```
sudo apt install -y chromium-browser chromium-chromedriver
/usr/bin/chromium-browser --version
/usr/bin/chromedriver --version
tesseract --list-langs
```

Check that Chromium and ChromeDriver report compatible versions and that Tesseract lists eng. If the packages on your Ubuntu image install the executables elsewhere, update the two paths in src/utils/screenshot.py to match. Then test the browser and driver together as ubuntu.

```
cd /home/ubuntu/crimson/src
/usr/bin/python3 - <<'PY'
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from utils.screenshot import SeleniumScreenshot
options = SeleniumScreenshot().options
with webdriver.Chrome(
    service=Service("/usr/bin/chromedriver"), options=options
) as browser:
    browser.get("data:text/html,<title>Crimson browser check</title>")
    assert browser.title == "Crimson browser check"
    print("Browser and driver work together.")
PY
```

Snap Chromium leaves temporary files behind after each screenshot. Install the repository’s cleanup rule and timer, which remove them every 15 minutes.

```
cd /home/ubuntu/crimson-repo
sudo install -m 0644 worker/systemd/tmpfiles.d/crimson-chromium.conf /etc/tmpfiles.d/
sudo install -m 0644 worker/systemd/crimson-chromium-tmp-clean.service \
  worker/systemd/crimson-chromium-tmp-clean.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now crimson-chromium-tmp-clean.timer
```

#### Step 3 Connect the worker to the broker

recv.py reads BROKER_IP from the settings file when it starts. The worker uses that address for RabbitMQ and as its result-sync destination. The VM needs network access to the broker on TCP 5672 for RabbitMQ and TCP 22 for SSH, plus outbound access to fetch candidate websites.

On the broker, confirm RabbitMQ is listening on 0.0.0.0:5672, as set in rabbitmq.conf in Phase 1. Allow the worker VMs through the applicable firewall.

```
sudo rabbitmq-diagnostics listeners
sudo rabbitmqctl list_queues name messages_ready messages_unacknowledged consumers
```

Before installing Ollama or starting the worker, perform the CPU feature check in Phase 4, Step 0. Before attaching to a live queue, complete Phase 4, Step 1 and Phase 5, Steps 1 to 3, so the worker can classify pages and the broker can receive results.

Set up SSH result sync before connecting the worker to a live queue when you install by hand. install-worker.sh starts the workers before the key is authorized; until the key is added, confirmed results stay on the worker and are copied with the next confirmation after that. The worker uses /home/ubuntu/.ssh/id_ed25519 and connects to the broker as ubuntu. Phase 5, Step 3 creates the key and authorizes it on the broker. Test that SSH works without prompting, since systemd cannot answer an interactive prompt.

```
# On the worker, after authorizing its public key on the broker
broker=$(python3 /home/ubuntu/crimson-repo/deploy/envfile.py get \
  /home/ubuntu/.crimson_env.systemd BROKER_IP)
ssh -i /home/ubuntu/.ssh/id_ed25519 -o BatchMode=yes ubuntu@$broker \
  'test -w /home/ubuntu/storage/crimson-archive && command -v rsync'
```

#### Step 4 Install and start the worker

On the worker, install the systemd template. Its ExecStart uses /usr/bin/python3 and passes %i as SYSNO. Systemd substitutes the instance name, which Crimson uses in its log and output paths.

```
cd /home/ubuntu/crimson-repo
sudo install -m 0644 worker/systemd/crimson-worker@.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now crimson-worker@1.service
systemctl status crimson-worker@1.service --no-pager
sudo journalctl -u crimson-worker@1.service -n 50 --no-pager
```

Start with one instance for commissioning. After it passes, use the live instance pairs @1 and @1-2 on VM 1, @2 and @2-2 on VM 2, and @3 and @3-2 on VM 3. Each instance takes one unacknowledged hostname at a time. Use a unique SYSNO for every instance on every VM to keep its results in a separate directory.

#### Step 5 Verify collection and screening

On the broker, check that cryptoscams shows a consumer. On a fresh rollout, it can stay empty until the first Phase 2 candidates finish their 12-hour incubation. For an intentional early test, src/test_pipeline.py on the broker puts names straight on cryptoscams. By default it moves the 3 oldest names from incubation_queue (--count changes how many); on a new broker these are usually sites that are not live yet, so the worker logs them as unreachable, which proves the queue path and little else. To test the later stages (screenshot, classifier, copying to the broker), send a domain you know is live and passes the content filter with --domain, which leaves incubation alone. Run it on the broker with the RabbitMQ settings loaded:

```
cd /home/ubuntu/crimson/src
set -a; . /home/ubuntu/.crimson_env.systemd; set +a
/usr/bin/python3 test_pipeline.py                        # the 3 oldest incubating names
/usr/bin/python3 test_pipeline.py --domain example.org  # one chosen domain
```

On the worker, look under `/home/ubuntu/crimson/src/logs/<SYSNO>/<YYMMDD>/`. For worker @1, find the most recent log files with:

```
cd /home/ubuntu/crimson/src
find logs/1 -type f -name 'worker.txt' -print
```

Look for a Received entry followed by a Done entry for the same hostname. The deployed worker requires at least 300 bytes of cleaned HTML text and applies the HTML content filter before taking a screenshot. It then requires at least 300 bytes of cleaned OCR text and screens the combined HTML and OCR text. The model receives the cleaned OCR text. A hostname can finish successfully with a screened-out result. Look for short_html_text.txt, short_ocr_text.txt, and content_excluded_html.txt when diagnosing these decisions.

#### Troubleshoot the worker

- No consumer on cryptoscams from this worker. Signs: cryptoscams shows fewer than 6 consumers, and the worker's restart count climbs or its journal shows connection errors. recv.py writes its reason for exiting to exit.txt. On the broker, the RabbitMQ log shows when and why each worker's connection closed.

```
# on the worker
systemctl show 'crimson-worker@*' -p Id -p ActiveState -p NRestarts
sudo journalctl -u 'crimson-worker@*' -n 30 --no-pager
cat /home/ubuntu/crimson/src/logs/*/$(TZ=America/New_York date +%y%m%d)/exit.txt \
  2>/dev/null | tail
grep '^BROKER_IP=' /home/ubuntu/.crimson_env.systemd
nc -zv <BROKER_IP> 5672
# on the broker
sudo rabbitmqctl list_connections -q user peer_host state
sudo grep -A2 'closing AMQP connection' /var/log/rabbitmq/rabbit@*.log | tail -n 20
```

After a broker outage, restart every worker instance: workers keep a dead connection and take no more work (October 12–13, 2026).

- A consumer is attached but nothing is received. Signs: worker.txt has no new Received lines while cryptoscams shows ready messages. Compare the queue with the newest worker lines:

```
# broker
sudo rabbitmqctl list_queues -q name messages_ready messages_unacknowledged consumers
# worker
tail -n 3 /home/ubuntu/crimson/src/logs/*/$(TZ=America/New_York date +%y%m%d)/worker.txt
```

If cryptoscams has no ready messages, Phase 2 has not released any yet. If it has ready messages and the worker still takes none, restart the worker.

- Pages are fetched but screenshots or OCR fail. Signs: worker.txt shows "screenshot failure." or "OCR failure." for most reachable domains, and nothing is confirmed (VM3, November 5–6, 2026: every screenshot failed after a Chromium update). Since December 1, 2026 the screenshot error is in errors.txt:

```
cd /home/ubuntu/crimson/src/logs/1/$(TZ=America/New_York date +%y%m%d)
grep -c ' Done .*screenshot failure' worker.txt
grep ',screenshot,' errors.txt | cut -d, -f3 | cut -d: -f1 | sort | uniq -c | sort -rn
snap list chromium
chromium-browser --headless=new --no-sandbox --disable-gpu --screenshot=$HOME/t.png \
  https://example.com
tesseract --list-langs
```

If the headless test fails after a Chromium update, run sudo /usr/lib/snapd/snap-discard-ns chromium and test again (see the Incident playbook).

- A domain logs Received but takes a long time. Signs: the gap between a Received line and its Done line is minutes, and RabbitMQ drops the worker for missed heartbeats. The worker gives each domain 300 seconds, then logs a Worker_Timeout and moves on; the timed-out domain is acknowledged and does not return to the queue.

```
cd /home/ubuntu/crimson/src/logs/1/$(TZ=America/New_York date +%y%m%d)
grep Worker_Timeout needs_retry.txt | tail
sort -t, -k2 -nr time_screenshot.txt | head      # slowest screenshots, in seconds
sort -t, -k2 -nr time_availability.txt | head    # slowest fetches
ps -eo pid,ppid,etimes,pcpu,rss,comm | awk '$2==1 && $6 ~ /chrom/'   # Chrome left running
```

A Chrome process with parent PID 1 at high CPU is a leftover browser; see the Incident playbook to stop its scope.

Phase 3 is ready when the worker consumes a hostname from cryptoscams, records a completed screening outcome, and can run the screenshot and OCR path when the page needs it. A confirmed scam result is unnecessary for verifying this phase.

### Phase 4 HYIP Classification

Phase 4 takes the cleaned page text that passes Phase 3 screening and decides whether the site appears to be a high-yield investment program (HYIP) scam. It runs inside the same recv.py worker on each Ubuntu worker VM. There is no separate classifier service or RabbitMQ queue to create. The worker calls local Ollama first and uses OpenAI as a fallback for uncertain results. deploy/install-worker.sh checks the CPU flags and does Step 1; Step 2’s settings come from the settings file.

#### Step 0 Verify CPU features on the worker VM

On Crimson’s GPU-less workers, Ollama runs inference on the CPU. During troubleshooting, CPU and memory usage looked normal, but inference was still slow. The workers used the KVM kvm64 CPU model, which exposes a limited set of CPU features to the guest. In our case, the guest lacked newer vector instructions, so Ollama used a slower CPU compute path. Missing vector instructions can explain slow inference even when the VM has enough RAM and vCPUs.

On each worker, run:

```
lscpu | grep -E '^Model name:'
grep -m1 '^flags' /proc/cpuinfo |
  grep -oE '\b(avx|avx2|fma|f16c|sse4_1|sse4_2)\b'
```

For this deployment, check that the Ubuntu guest exposes avx, avx2, fma, and f16c before commissioning a CPU-only worker. The command also reports SSE4 flags for diagnosis. This is Crimson’s performance check for the worker setup. Ollama can run with fewer features by using a slower path.

Live verification. All three workers exposed avx, avx2, fma, f16c, sse4_1, and sse4_2 during the SSH audit. The guest’s QEMU CPU label did not identify the hypervisor profile. The exact profile and the before-and-after speed comparison remain unverified.

If a worker uses kvm64 and the flags are missing, have the VM administrator change the virtual CPU model in the hypervisor, then fully shut down and start the VM. Haswell-noTSX-IBRS and Cascadelake-Server are candidate profiles if supported by the physical host and any hosts the VM can migrate to. Host passthrough is another option when migration compatibility permits it. The exact replacement profile and its performance gain were not independently verified.

After the change, rerun the flag check inside Ubuntu. Then rerun the same Ollama request with the same model and prompt, comparing warmed-up runs so model loading does not skew the result. Check Ollama’s eval_count and eval_duration to compare generation speed. The Phase 4 worker gives Ollama 90 seconds per request, so slow local inference can cause otherwise classifiable pages to escalate to OpenAI.

#### Step 1 Install and verify Ollama

Run these commands on each worker VM as ubuntu. The current worker calls llama3.2:3b at http://localhost:11434/api/chat. The install pins Ollama 0.31.1, the version on VMs 2 and 3; VM 1 has 0.30.8. The repository’s drop-in 90-prompt-cache.conf, on all three live workers, sets LLAMA_ARG_CACHE_RAM=512. Ollama's installer needs the zstd package (installed in Phase 3, Step 1); without it the installer stops with "This version requires zstd for extraction".

```
curl -fsSL https://ollama.com/install.sh | OLLAMA_VERSION=0.31.1 sh
cd /home/ubuntu/crimson-repo
sudo install -D -m 0644 worker/systemd/ollama.service.d/90-prompt-cache.conf \
  /etc/systemd/system/ollama.service.d/90-prompt-cache.conf
sudo systemctl daemon-reload
sudo systemctl enable ollama
sudo systemctl restart ollama
ollama pull llama3.2:3b
ollama list
```

VMs 2 and 3 also have a second drop-in, override.conf, with OLLAMA_KEEP_ALIVE=-1. recv.py already sends keep_alive -1 with every request, so that one changes nothing for Crimson, and the repository leaves it out. The live workers had llama3.2:3b installed with model ID a80c4f17acd5.

Test the local chat endpoint with a short prompt. This also checks that Ollama returns the token probability information Crimson uses to score answers. Look for a reply under message and a populated logprobs field.

```
curl --fail-with-body --silent --show-error --max-time 90 \
  http://localhost:11434/api/chat \
  -H 'Content-Type: application/json' \
  -d '{"model":"llama3.2:3b","stream":false,"logprobs":true,"top_logprobs":5,
       "messages":[{"role":"user","content":"Reply with the word ready."}]}'
```

This checks the model and API independently of the queue. Step 4 checks that Crimson itself sends screened page text to the classifier.

#### Step 2 Configure the OpenAI fallback

The worker requirements include the openai package (2.45.0 on the live workers). For the full two-model setup, the worker needs outbound HTTPS access to the OpenAI API and a valid API key with access to gpt-4o-mini, Crimson’s default fallback model. Set both in the settings file:

```
OPENAI_API_KEY=replace-with-your-api-key
OPENAI_MODEL=gpt-4o-mini
```

OPENAI_MODEL is optional when using the default. If you change it, the replacement needs to support the structured JSON response and token log probabilities that recv.py requests. Without an API key, confident local decisions can still complete. Cases that require the fallback will be logged for retry if the API call fails.

#### Step 3 Start or restart the shared worker

If the worker is already running, restart it to load new settings. Use the instance name assigned to that VM.

```
# Example for worker instance 1
sudo systemctl restart crimson-worker@1.service
systemctl status ollama crimson-worker@1.service --no-pager
sudo journalctl -u crimson-worker@1.service -n 50 --no-pager
```

On a fresh worker where the unit is installed but hasn’t been started, use sudo systemctl enable --now crimson-worker@1.service. Classification begins when that worker receives a candidate that passes content screening.

#### Step 4 Verify both classification paths

1. Local decision. Ollama evaluates the page text and returns a yes or no with a reason. Crimson derives confidence from the model’s answer-token probabilities. A valid local answer with a score of 81 or higher is used directly.

2. Fallback decision. If Ollama is unavailable, returns an unusable answer, or scores below 81, Crimson sends the cleaned page text to OpenAI and uses its verdict.

3. Final outcome. A yes with confidence above 80 can be recorded as a confirmed HYIP. A positive result whose reason indicates unreadable text goes to follow-up. OpenAI errors and refusals also go to needs_retry.txt. A confirmed verdict is the handoff to enrichment.

For worker @1, find the classifier logs by running:

```
cd /home/ubuntu/crimson/src
find logs/1 -type f \( \
  -name 'ollama_verdicts.txt' -o \
  -name 'ollama_escalations.txt' -o \
  -name 'openai_usage.txt' -o \
  -name 'llm_scams.txt' -o \
  -name 'needs_retry.txt' -o \
  -name 'errors.txt' \
\) -print
```

Follow the same hostname through the dated logs. ollama_verdicts.txt shows that a page reached classification. For an escalated hostname, ollama_escalations.txt records why it went to OpenAI, and openai_usage.txt records the returned token usage. Check the worker outcome or needs_retry.txt as well, since a recorded API response alone doesn’t establish that Crimson accepted the verdict.

#### Step 5 Troubleshoot classification

- The worker processes domains but no Ollama verdicts appear. Signs: ollama_verdicts.txt is empty or not growing while worker.txt grows. Only pages that pass both content filters reach a model, so first see where pages stop (Investigating the pipeline has more):

```
cd /home/ubuntu/crimson/src/logs/1/$(TZ=America/New_York date +%y%m%d)
grep ' Done ' worker.txt | sed -E 's/.* Done [^ ]+ //' | sort | uniq -c | sort -rn
wc -l ollama_verdicts.txt
```

- Ollama is unavailable, or nearly every page escalates. Signs: errors.txt shows "Ollama connection error" or "escalating to OpenAI", and ollama_escalations.txt grows almost as fast as ollama_verdicts.txt. From October 18 to 20, 2026 the requests failed at the 90-second limit because four recv.py copies per VM made Ollama several times slower; Ollama's journal showed the slow requests.

```
systemctl status ollama --no-pager
ollama list; ollama ps
# status and time per request
sudo journalctl -u ollama --since "-1 hour" --no-pager | grep GIN | tail -n 20
cd /home/ubuntu/crimson/src/logs/1/$(TZ=America/New_York date +%y%m%d)
grep -c 'Ollama' errors.txt; wc -l ollama_verdicts.txt ollama_escalations.txt
# answers and scores
cut -f3 ollama_verdicts.txt | cut -d, -f3,4 | sort | uniq -c | sort -rn | head
```

Then repeat the local API test in Step 1 and check the number of recv.py copies (two per VM).

- Escalations appear but OpenAI calls fail. Signs: errors.txt shows "OpenAI API Error" or "OpenAI refusal", and the pages land in needs_retry.txt. The error type says which: AuthenticationError is the key, NotFoundError the model name, RateLimitError the account's limit or credit, APIConnectionError the network.

```
cd /home/ubuntu/crimson/src/logs/1/$(TZ=America/New_York date +%y%m%d)
grep 'OpenAI' errors.txt | cut -d, -f2,3 | sort | uniq -c | sort -rn
tail -n 5 openai_usage.txt
curl -sS -o /dev/null -w '%{http_code}\n' https://api.openai.com/v1/models
```

The curl line should print 401 (reachable, no key sent). After changing the key or model in the settings file, restart the worker instances.

- A domain lands in needs_retry.txt. Treat it as a follow-up item: the worker has already acknowledged the queue message, so the log entry alone does not put the domain back on the queue. The second column says why (an API error, Worker_Timeout, or flagged_but_unreadable).

```
cut -f3- /home/ubuntu/crimson/src/logs/*/$(TZ=America/New_York date \
  +%y%m%d)/needs_retry.txt | cut -f2 | sort | uniq -c
```

Phase 4 is ready when a screened page produces a local verdict and an escalated page completes through the OpenAI fallback. A confirmed scam is unnecessary to verify either path.

### Phase 5 Enrichment and Storage

Phase 5 starts when a worker records a confirmed HYIP verdict. The same recv.py process collects additional evidence, writes it locally, and copies it to the broker over SSH using rsync. There is no separate Phase 5 service or queue. The setup is complete when a confirmed result and its screenshot evidence are present on both the worker and the broker. Step 1's disk is set up by hand; deploy/install-broker.sh checks it, makes its link and does Step 6 on the broker. deploy/install-worker.sh does Step 2, creates the worker’s key for Step 3, and does Step 6 on the worker.

#### Step 1 Prepare storage on the broker

SSH to the broker as ubuntu. The current deployment uses `<BROKER_IP>`. The workers send their results to Crimson's archive, /home/ubuntu/storage/crimson-archive, on the broker's second disk (200 GB on the live broker; the system disk is 31 GB). It must be writable by ubuntu, the account the workers use for SSH. /home/ubuntu/crimson/collected_results, the folder's name before December 2026, is a link to it. See "The archive" under Operating Crimson for what the archive holds and how it is packaged each month.

Two settings protect the broker if the disk is ever missing. nofail in fstab lets the VM boot without it; without nofail, systemd stops the boot in emergency mode. The empty mount-point folder underneath is made immutable (chattr +i) before the disk is mounted over it, so a copy that arrives while the disk is missing fails instead of filling the system disk.

```
sudo apt install -y rsync zstd
lsblk -f                                   # find the archive disk, e.g. /dev/sdb1
sudo mkfs.ext4 /dev/sdb1                   # ONLY for a new, empty disk: this erases it
sudo blkid -s UUID -o value /dev/sdb1      # its UUID, for the fstab line
mkdir -p /home/ubuntu/storage
sudo chattr +i /home/ubuntu/storage        # while nothing is mounted on it
echo 'UUID=<UUID> /home/ubuntu/storage ext4 defaults,nofail 0 2' | sudo tee -a /etc/fstab
sudo systemctl daemon-reload && sudo mount /home/ubuntu/storage
sudo chown ubuntu:ubuntu /home/ubuntu/storage
mkdir -p /home/ubuntu/storage/crimson-archive
ln -s /home/ubuntu/storage/crimson-archive /home/ubuntu/crimson/collected_results
findmnt /home/ubuntu/storage && test -w /home/ubuntu/storage/crimson-archive && echo ready
```

If the archive disk survived and is attached to a rebuilt broker, skip mkfs: mounting it brings back every package and copy. install-broker.sh checks the mount and makes the link, but does not do the steps above.

The worker’s rsync --mkpath option creates the nested result and evidence directories during transfer. Each worker instance writes under its own SYSNO, so keep instance names unique across VMs.

#### Step 2 Check enrichment dependencies on each worker

The worker requirements install python-whois, iocsearcher, Beautiful Soup, and curl_cffi. The worker VMs use /usr/bin/python3 and rsync 3.2.7. Check imports and confirm that rsync supports --mkpath.

```
/usr/bin/python3 -c 'import whois; from iocsearcher.searcher import Searcher
from bs4 import BeautifulSoup; from curl_cffi import requests'
rsync --help | grep -F -- --mkpath
```

The worker uses DNS to resolve the candidate hostname to an IPv4 address, queries WHOIS for the registration date, and sends the resolved IP to http://ip-api.com for network and location information. The IP endpoint used by the current code requires no API key. If the worker network restricts outbound requests, verify access to the configured IP endpoint over HTTP and to the WHOIS servers needed by the lookup. IOC extraction runs locally against the HTML already fetched by the worker.

#### Step 3 Give each worker SSH access to the broker

The worker expects a private key at /home/ubuntu/.ssh/id_ed25519 with no passphrase, because systemd cannot type one. install-worker.sh creates it and prints the public key. The broker accepts only key logins (PasswordAuthentication no), so ssh-copy-id cannot install the first key. Add it from a machine that can already log in to the broker. On a new deployment that is the VM administrator's machine or the broker's console, since the VM administrator sets up the first login when creating the VM; ask them to add the key, or for access. Copy the one-line key the script printed (or cat id_ed25519.pub) into a file there, for example worker1.pub, by pasting it or with scp. Then connect once by hand from the worker. ssh shows the broker’s host key fingerprint and asks whether to trust it; compare it with the fingerprint printed on the broker itself, and type yes only if they match. Until that first connection, BatchMode logins fail with "Host key verification failed".

```
# 1. On the worker: create the key if the install script did not, and print it
ssh-keygen -t ed25519 -f /home/ubuntu/.ssh/id_ed25519 -N ''   # only if it does not exist
cat /home/ubuntu/.ssh/id_ed25519.pub
# 2. On a machine that can already log in to the broker: save the printed line as worker1.pub,
#    then append it to the broker's authorized_keys (put the broker's address in place of <BROKER_IP>)
ssh ubuntu@<BROKER_IP> 'cat >> /home/ubuntu/.ssh/authorized_keys' < worker1.pub
# 3. On the broker (or ask the VM administrator): the fingerprint the worker should see
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
# 4. On the worker: connect once by hand, compare the fingerprint, and type yes
broker=$(python3 /home/ubuntu/crimson-repo/deploy/envfile.py get \
  /home/ubuntu/.crimson_env.systemd BROKER_IP)
ssh -i /home/ubuntu/.ssh/id_ed25519 ubuntu@$broker true
# 5. On the worker: check that it can log in without any prompt
ssh -o BatchMode=yes -o IdentitiesOnly=yes \
  -i /home/ubuntu/.ssh/id_ed25519 ubuntu@$broker \
  'test -w /home/ubuntu/storage/crimson-archive && command -v rsync'
```

A successful test prints the broker’s rsync path. If it fails, verify that TCP 22 is reachable, the public key is authorized for the broker’s ubuntu account, and the key can be used without a prompt by the systemd worker. If you provisioned the broker at a different address, use that address here and check BROKER_IP in the worker’s settings file. recv.py uses it for both RabbitMQ and the SSH destination.

#### Step 4 Verify the transfer before waiting for a positive result

Run this on the worker to send a small test file using the same SSH account and --mkpath behavior as the worker. It writes to a separate _setup_check directory.

```
broker=$(python3 /home/ubuntu/crimson-repo/deploy/envfile.py get \
  /home/ubuntu/.crimson_env.systemd BROKER_IP)
probe=$(mktemp)
printf 'Crimson Phase 5 storage check\n' > "$probe"
rsync -avz --mkpath --timeout=60 \
  -e 'ssh -i /home/ubuntu/.ssh/id_ed25519 -o BatchMode=yes -o ConnectTimeout=20' \
  "$probe" \
  "ubuntu@$broker:/home/ubuntu/storage/crimson-archive/_setup_check/$(hostname).txt"
```

On the broker, verify that the file exists and contains Crimson Phase 5 storage check. This proves that the worker can write through SSH and that rsync can create the destination path. It does not require a classified site.

#### Step 5 Verify a confirmed result end to end

Leave the Phase 3 and 4 worker service running. When a site is confirmed, Phase 5 collects the page title, cleaned text, JavaScript references, WHOIS creation date, IP information, and indicators found in the HTML, such as cryptocurrency addresses or contact details. The result also includes the classifier’s model, verdict, confidence, and reason. The result log contains one timestamp-prefixed JSON record per line.

For worker crimson-worker@1, compare these locations after a confirmed result:

- On the worker, look in `/home/ubuntu/crimson/src/results/1/results.log.<YYMMDD>` for the result and `/home/ubuntu/crimson/src/data/1/check/<YYMMDD>/` for the screenshot evidence.

- On the broker, look in /home/ubuntu/storage/crimson-archive/results/1/ and /home/ubuntu/storage/crimson-archive/data/1/check/ for the corresponding copies.

The worker runs two transfers after each confirmation, one for the result directory and one for the evidence directory. Verify both copies. The result file can arrive even if the evidence transfer fails. This is also the storage handoff. The Phase 6 feeder reads each worker VM’s local result logs, while the broker holds the centralized copies.

#### Step 6 Start the archive jobs

Each worker copies what the live copy does not send (logs, screenshots that never reached check/, the crawler's output) to the archive every day, and packages every finished month there; the broker packages its own logs. "The archive" under Operating Crimson explains both. On each worker:

```
cd /home/ubuntu/crimson-repo
sudo install -m 0644 worker/systemd/crimson-archive.service \
  worker/systemd/crimson-archive.timer /etc/systemd/system/
# VM2 and VM3 only: their package day (3 on VM2, 4 on VM3; VM1 keeps the default, 2)
sudo mkdir -p /etc/systemd/system/crimson-archive.service.d
printf '[Service]\nEnvironment=CRIMSON_ARCHIVE_PACKAGE_DAY=3\n' | \
  sudo tee /etc/systemd/system/crimson-archive.service.d/package-day.conf
sudo systemctl daemon-reload
sudo systemctl enable --now crimson-archive.timer
# a dry run changes nothing
cd /home/ubuntu/crimson/src && python3 crimson_archive.py archive --dry-run
```

On the broker:

```
cd /home/ubuntu/crimson-repo
sudo install -m 0644 broker/systemd/crimson-archive-broker-logs.service \
  broker/systemd/crimson-archive-broker-logs.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now crimson-archive-broker-logs.timer
# a dry run changes nothing
python3 /home/ubuntu/crimson/src/archive_broker.py broker-logs --dry-run
```

The worker's dry run ends with "== daily copy OK". Run by hand, the job uses package day 2 unless CRIMSON_ARCHIVE_PACKAGE_DAY is set in the shell; the timer's runs read the drop-in (systemctl cat crimson-archive.service shows it). If it fails at the first copy, the worker cannot log in to the broker (Step 3) or the archive disk is not mounted (Step 1).

#### Troubleshoot enrichment and storage

- A result exists on the worker but not on the broker. Signs: the domain is in the worker's results.log and llm_scams.txt but not in the broker's archive, and rsync-failure.txt appears in the worker's dated log folder. Since mid-October 2026 every copy has also printed "REMOTE HOST IDENTIFICATION HAS CHANGED" in the worker's journal; that warning alone does not stop the copy. If the archive disk is not mounted on the broker (findmnt /home/ubuntu/storage prints nothing), every copy fails with "Operation not permitted" from the immutable mount point: mount the disk, and the next copy catches up.

```
# on the worker
cd /home/ubuntu/crimson/src
cat logs/*/$(TZ=America/New_York date +%y%m%d)/rsync-failure.txt 2>/dev/null | tail
sudo journalctl -u 'crimson-worker@*' --since today --no-pager | grep -iE \
  'rsync|ssh|denied|mkpath' | tail
broker=$(python3 -c "import crimson_settings as s; print(s.setting('BROKER_IP'))")
ssh -i /home/ubuntu/.ssh/id_ed25519 -o BatchMode=yes ubuntu@$broker \
  'findmnt /home/ubuntu/storage; df -h /home/ubuntu/storage; test -w /home/ubuntu/storage/crimson-archive && echo writable'
# on the broker
ls -lt /home/ubuntu/storage/crimson-archive/results/1/ | head -3
```

- The result arrived but the evidence folder did not. The two copies (results, then the screenshot folder) succeed or fail independently. Check the worker's local folder first, then the broker's:

```
# worker
ls /home/ubuntu/crimson/src/data/1/check/$(TZ=America/New_York date +%y%m%d)/ | head
ls /home/ubuntu/storage/crimson-archive/data/1/check/$(TZ=America/New_York date \
  +%y%m%d)/ | head   # broker
```

- WHOIS, IP or IOC fields are missing. Signs: the result's creation_date is NotFound, or ip_info or ioc is null. errors.txt names the step that failed. "Whois command returned no output" is common for new or unusual domains; an empty IOC object can also mean the page had no indicators.

```
cd /home/ubuntu/crimson/src/logs/1/$(TZ=America/New_York date +%y%m%d)
grep -oE '(get_domain_creation_date|IPAPI|getIPInfo|getioc) \(\),[^,]{0,60}' errors.txt | \
  sort | uniq -c | sort -rn | head
```

- A copy failed and no new site has been confirmed since. The next confirmation copies the whole results and evidence folders again, and the daily archive job (crimson-archive.timer) re-sends every finished day, so the missed files are caught up either way. To catch up now, run the archive job's copy by hand from the worker:

```
cd /home/ubuntu/crimson/src && python3 crimson_archive.py copy
```

Live verification. The broker had both results and data directories for all six active worker IDs. Older worker IDs were also present from previous runs. Commission a new worker by matching a single confirmed hostname and date in the local result record, local evidence directory, and both broker copies.

Phase 5 passes its initial setup check when the test file reaches the broker. It passes end-to-end verification when a confirmed site’s result record and screenshot evidence both reach the correct broker directories.

### Phase 6 Authenticated Crawling

Phase 6 takes confirmed HYIP results from Phase 5 and collects additional evidence from sites where authorized test access is available. It runs on the Ubuntu worker VMs, using each VM’s local result logs. The crawler can capture screenshots and save HTML from authenticated pages. The post-processing scripts extract wallet indicators from saved pages and build wallets.csv. This phase has its own systemd service and timer. It does not consume a RabbitMQ queue. deploy/install-worker.sh does Steps 1 and 3 and installs Step 5’s units, but does not enable the timer.

#### Step 1 Prepare the worker

The crawler lives in src/authentication_crawling, copied from the repository’s worker/crawler folder in Phase 3, Step 1, and uses the same /usr/bin/python3 setup. It adds SeleniumBase and uses Xvfb to run a graphical browser session on a server without a desktop; worker/crawler/requirements.txt and the xvfb package from Phase 3 install both. The default Chromium path is /usr/bin/chromium-browser. The post-processing shell script also needs the iocsearcher executable on its PATH.

```
/usr/bin/python3 -c 'from seleniumbase import Driver; from sbvirtualdisplay import Display'
/usr/bin/chromium-browser --version
command -v Xvfb
test -x /home/ubuntu/.local/bin/iocsearcher
```

The crawler unit invokes /usr/bin/python3 and includes /home/ubuntu/.local/bin in PATH for post-processing. On all three worker VMs, SeleniumBase was 4.58.0 and iocsearcher was 2.8.3.

#### Step 2 Verify the handoff from Phase 5

feeder.py reads local results from `/home/ubuntu/crimson/src/results/*/results.log.*`. It normalizes the hostnames, appends new entries to urls.txt, and saves its deduplication state in fed_domains.txt. The crawler separately records its position in crawled_urls.txt. Keep these files together across restarts and redeployments so the crawler can resume its work.

First, check which entries the feeder would add.

```
cd /home/ubuntu/crimson/src/authentication_crawling
/usr/bin/python3 feeder.py \
  --results '/home/ubuntu/crimson/src/results/*/results.log.*' \
  --dry-run
```

Keep the glob quoted. The feeder expands it itself and can read results from multiple worker instances on the VM. On a clean start, “no new confirmed-scam domains to add” is expected until Phase 5 produces local results. The dry run writes no entries and leaves the feeder state untouched.

#### Step 3 Check email and reporting before the first run

1. Sign up for Mailinator Verified Pro. Crimson’s current email-confirmation setup requires the Verified Pro plan. On Mailinator’s plan page, select Get Verified under Verified Pro and complete the verification process. Once your account is active, sign in and open Team Settings. Copy the Private Domain and API Token. Use the domain exactly as shown, without the @ or inbox name. For example, if your test address is crimson-check@your-team.testinator.email, enter your-team.testinator.email. The live account’s private domain also ends in .testinator.email.

2. Save the settings on each crawler VM. As ubuntu, open the settings file and fill in MAILINATOR_DOMAIN and MAILINATOR_API_KEY, the crawler’s sign-up values CRAWLER_PASSWORD, CRAWLER_PASSWORD_ALT and CRAWLER_SECOND_SECRET, and the Scam Busters values SCAMBUSTERS_FORM_ID, SCAMBUSTERS_REPORTER and SCAMBUSTERS_TEAM. The comments above ACCOUNT_PASSWORD, ACCOUNT_PASSWORD_ALT and SECOND_SECRET in crawler_script.py say what sites accept. FORM_ID is the ID in the Scam Busters form link below. Enter secrets in the file editor so they stay out of shell history and the repository.

```
nano /home/ubuntu/.crimson_env.systemd
```

3. Check that the crawler can read them. crawler_script.py and submit_scambusters.py read these values from the settings file on every run, so nothing else changes. This prints each name with set or EMPTY, never the value; the crawler refuses to sign up while any of the first five is EMPTY, and submit_scambusters.py refuses to post while any of the last three is:

```
cd /home/ubuntu/crimson/src
python3 - <<'EOF'
import crimson_settings as s
for k in ('MAILINATOR_DOMAIN', 'MAILINATOR_API_KEY', 'CRAWLER_PASSWORD',
          'CRAWLER_PASSWORD_ALT', 'CRAWLER_SECOND_SECRET', 'SCAMBUSTERS_FORM_ID',
          'SCAMBUSTERS_REPORTER', 'SCAMBUSTERS_TEAM'):
    print(k, 'set' if s.setting(k) else 'EMPTY')
EOF
```

Then send a test message to an inbox on the private domain and confirm it appears in Private Team Inbox. Use an authorized test site to verify that the crawler can retrieve its confirmation email.

Scam Busters reporting. The crawler service creates .scambusters-crawl-start before crawling and calls submit_scambusters.py with --submit --since-file .scambusters-crawl-start. This sends qualifying reports from the current pass. Post-run commands can execute even if the crawl fails. Keep the schedule stopped during initial setup and review the standalone dry run first. Each VM records what it sent in scambusters_submitted.csv; preserve it if migrating an existing deployment.

Scam Busters reporting form: `https://docs.google.com/forms/d/e/<SCAMBUSTERS_FORM_ID>/viewform`

#### Step 4 Commission with an authorized test site

Use a site you control or have explicit permission to test. Verify that its test signup or login works, that the crawler can capture the authenticated page, and that it saves the expected evidence. The crawler’s --url option is for a one-site test and leaves the batch input and resume checkpoint alone. Check logs/logfile.log and hyip_evidence.json after the run. Batch evidence files use the `hyip_evidence_<domain>`.json naming pattern.

```
cd /home/ubuntu/crimson/src/authentication_crawling
/usr/bin/python3 crawler_script.py --url https://your-test-site.example/
```

After you have saved test HTML, run the post-processing steps from the crawler directory. Use a clean test checkout or evidence directory so the test only processes the files you intend.

```
cd /home/ubuntu/crimson/src/authentication_crawling
export PATH="/home/ubuntu/.local/bin:$PATH"
bash iocs_searcher.sh "$PWD"
/usr/bin/python3 build_wallets.py
/usr/bin/python3 submit_scambusters.py --dry-run
```

iocs_searcher.sh appends findings to iocs_results and tracks files it has already processed in iocs_results.log. The wallet builder writes wallets.csv. For a complete test of wallet extraction, use a fixture with a known test wallet and check the resulting row. A fixture without wallet indicators can produce an empty CSV. The reporting dry run lets you inspect what would be submitted.

#### Step 5 Understand the schedule and logs

The current deployment uses crimson-crawler.service for one crawl pass and crimson-crawler.timer to schedule it. The base timer is set to 03:00 UTC on the deployment’s UTC hosts. The VM 2 and VM 3 drop-ins replace that slot with 08:00 UTC and 11:00 UTC. Each drop-in clears the inherited calendar entry before setting the new one, so the three passes never share the Mailinator account at the same time. The timer is persistent, so a missed run can start immediately when the timer is activated. The service also defines per-pass site and Mailinator budgets.

Install the crawler service and timer, and only the timer drop-in for that worker VM. install-worker.sh writes the drop-in for the time given with --crawler-time. Verify that the effective configuration has the intended slot, Python interpreter, PATH, and submission mode before commissioning with an authorized test. The November 28 audit observed successful recent crawler service runs and live submissions in the VM 2 and VM 3 journals.

```
cd /home/ubuntu/crimson-repo
sudo install -m 0644 worker/systemd/crimson-crawler.service \
  worker/systemd/crimson-crawler.timer /etc/systemd/system/
# The drop-in for this VM's slot, as install-worker.sh writes it: VM 2 08:00, VM 3 11:00.
# VM 1 keeps the base 03:00 slot: skip the next three lines there and remove any old drop-in
# with sudo rm -f /etc/systemd/system/crimson-crawler.timer.d/schedule.conf
SLOT=08:00
sudo mkdir -p /etc/systemd/system/crimson-crawler.timer.d
printf '[Timer]\nOnCalendar=\nOnCalendar=*-*-* %s:00\n' "$SLOT" | \
  sudo tee /etc/systemd/system/crimson-crawler.timer.d/schedule.conf
sudo systemctl daemon-reload
systemctl cat crimson-crawler.timer | grep OnCalendar
```

For an installed unit, these commands inspect the configuration and logs.

```
systemctl cat crimson-crawler.service crimson-crawler.timer
systemctl list-timers --all crimson-crawler.timer   # "0 timers listed" until the timer is enabled
sudo journalctl -u crimson-crawler.service -n 100 --no-pager
tail -n 50 /home/ubuntu/crimson/src/authentication_crawling/logs/logfile.log
```

- The feeder finds no domains. Signs: the pass logs "no new confirmed-scam domains to add" and urls.txt does not grow. The feeder reads only this worker's results; a site on the broker may belong to another worker.

```
cd /home/ubuntu/crimson/src/authentication_crawling
ls -lt /home/ubuntu/crimson/src/results/*/ | head
/usr/bin/python3 feeder.py --results '/home/ubuntu/crimson/src/results/*/results.log.*' \
  --dry-run
wc -l urls.txt fed_domains.txt crawled_urls.txt
```

If urls.txt is long but the pass crawls nothing, the checkpoint in crawled_urls.txt may point at a URL that is no longer in urls.txt (November 18, 2026). Move crawled_urls.txt aside and the next pass starts from the top.

- The browser fails to start. Signs: the pass ends at once, and logs/logfile.log or the journal shows a SeleniumBase, Xvfb or Chromium error. Run the same checks as ubuntu; if they work by hand but not under systemd, compare the interpreter and PATH in the unit.

```
sudo journalctl -u crimson-crawler.service -n 60 --no-pager | grep -iE \
  'error|exception|xvfb|chrom' | tail
/usr/bin/python3 -c 'from seleniumbase import Driver; from sbvirtualdisplay import Display'
command -v Xvfb; /usr/bin/chromium-browser --version
systemctl show crimson-crawler.service -p Environment -p ExecStart
```

- The pass ends in a timeout. Signs: systemctl shows Result=timeout. On VM1, November 20–22, 2026, iocs_searcher.sh spent the unit's whole stop timeout on one 11 MB page. Check which step ran out of time:

```
systemctl show crimson-crawler.service -p Result -p ExecMainStartTimestamp -p \
  ExecMainExitTimestamp
sudo journalctl -u crimson-crawler.service --since today --no-pager | grep -E \
  'Crawl pass finished|iocs|submitted|Timeout' | tail
tail -n 5 /home/ubuntu/crimson/src/authentication_crawling/iocs_timeouts.log
```

- Sites are visited but no account is created or confirmed. Signs: hyip_evidence files show sign-up forms but the log shows no login, or the log shows the Mailinator budget reached. Count the outcomes and check the day's Mailinator use:

```
cd /home/ubuntu/crimson/src/authentication_crawling
grep -oE 'HYIP verdict: [A-Za-z]+' logs/logfile.log | sort | uniq -c
grep -iE 'mailinator|budget' logs/logfile.log | tail -n 10
cat mailinator_usage.json
```

- Screenshots exist but wallets.csv is empty. Signs: the crawler saved pages but iocs_results has no addresses. Check that HTML was saved, which pages were searched, and whether any page timed out:

```
cd /home/ubuntu/crimson/src/authentication_crawling
ls -d https_* | wc -l; tail -n 5 iocs_results.log; cat iocs_timeouts.log 2>/dev/null | \
  tail -n 5
grep -c . wallets.csv
```

- wallets.csv is on the worker but not on the broker. That is expected: the crawler units leave wallets.csv on each worker for its own reporting. Older copies on the live broker are from an earlier setup.

- Reports are not reaching Scam Busters. Signs: scambusters_submitted.csv stops growing after passes that found verdict-A sites. Failed posts are not recorded and are retried next pass; wallets whose coin could not be read wait in scambusters_review.csv.

```
cd /home/ubuntu/crimson/src/authentication_crawling
sudo journalctl -u crimson-crawler.service --since "-2 days" --no-pager | grep -iE \
  'submitted|failed|skip' | tail
tail -n 3 scambusters_submitted.csv; wc -l scambusters_review.csv
/usr/bin/python3 submit_scambusters.py --dry-run | tail -n 20
```

Phase 6 passes commissioning when the feeder discovers the expected Phase 5 records, an authorized test produces authenticated evidence, and the saved HTML yields the expected wallet output in a reporting dry run.

After commissioning passes, enable the schedule on each crawler VM and check that NEXT in the timer list shows that VM’s slot. Every scheduled pass submits its verdict-A sites to Scam Busters.

```
sudo systemctl enable --now crimson-crawler.timer
systemctl list-timers --all crimson-crawler.timer
```

## Operating Crimson

### Daily health check

Check all four VMs once a day. If anything is wrong, find it in the Incident playbook and e-mail the VM administrator straight away (see Outages, escalation and recovery). The normal figures below were measured November 28 to December 1, 2026.

On the broker:

```
systemctl --no-pager --plain list-units 'crimson*' rabbitmq-server.service
sudo rabbitmqctl list_queues -q name messages_ready consumers
sudo rabbitmq-diagnostics -q alarms
df -h / /home/ubuntu/storage
tail -n 3 /home/ubuntu/crimson/src/hourly_reports/hourly_report.log
python3 /home/ubuntu/crimson/src/archive_broker.py list | tail -n 5
```

- crimson-listener, crimson-filter@1, crimson-filter@2 and rabbitmq-server are active and running. crimson-listener-health.timer is active and waiting; its service only runs for a moment each minute, so it is usually not listed.
- urls has 2 consumers and stays near zero. cryptoscams has 6 consumers, one per worker instance, and usually sits at its cap of 1,000,000.
- No alarms are reported.
- The system disk (/) has at least 6 GB free. RabbitMQ blocks all publishing below 3 GB free.
- /home/ubuntu/storage is listed as its own disk (/dev/sdb1, 196 GB). If df shows it on /dev/sda1 instead, the archive disk is not mounted and the workers' copies are failing; see "The archive".
- archive_broker.py list shows every finished month's packages as dropped. A month's packages appear in its first days: VM1's and the broker's logs on the 2nd, VM2's on the 3rd, VM3's on the 4th. A package that still says uploaded or verified a day later means a run stopped partway; "The archive" says what to do.
- The hourly report shows about 6.3 million messages an hour. A count near zero means the feed or the listener has stopped. The first line appears an hour after the listener starts, so an empty report during the first hour is normal.

On each worker:

```
systemctl --no-pager --plain list-units 'crimson*' ollama.service
systemctl list-timers --all crimson-crawler.timer crimson-archive.timer
df -h /
sudo journalctl -u crimson-archive.service --since -2d --no-pager -o cat \
  | grep '^==' | tail -n 3
d=$(TZ=America/New_York date +%y%m%d)
for i in /home/ubuntu/crimson/src/logs/*/$d; do
  n=$(grep -c ' Done ' $i/worker.txt); c=$(cat $i/llm_scams.txt 2>/dev/null | wc -l)
  echo "$i: $n done, $c confirmed"
done
sudo journalctl -u crimson-crawler.service --since yesterday --no-pager | tail -n 3
```

- Both crimson-worker instances and ollama are active and running.
- The crawler timer shows its next run at that VM's slot (on a VM whose crawler is not enabled yet it lists 0 timers; systemctl cat crimson-crawler.timer shows the slot), and the last pass finished with "Crawl pass finished: 100 site(s) crawled" (fewer when urls.txt ran out).
- The counts grow through the day. With cryptoscams full, each instance checks about 70,000 domains and confirms about 70 to 110 sites a day. The log folders are named by New York date.
- The archive job's last run ended with "== daily copy OK" and "== monthly packages OK" (or "== nothing to package"). A FAILED line is not urgent, since nothing is deleted on a failure and the next day's run tries again, but find the cause before the next month starts; see "The archive".
- The disk is below 85%. Since the archive job moves each finished month to the broker, a worker holds about one month of results.

### Investigating the pipeline

Most domains never become a report, and that is by design: each stage drops most of what reaches it. This section shows how to see how many domains each stage dropped, why, and what happened to one particular domain. The commands only read files.

#### The funnel report

ops/funnel_report.py prints a day's counts for every stage on the VM it runs on, with the most common reasons for each drop. It is installed as /home/ubuntu/crimson/src/funnel_report.py.

```
python3 /home/ubuntu/crimson/src/funnel_report.py            # today, New York date
python3 /home/ubuntu/crimson/src/funnel_report.py 261201     # another log day
```

On the broker it shows the names the filters checked, matched, dropped as recent duplicates, and sent to incubation, and the queues as they are now. On a worker it shows, for each recv.py instance, every outcome with its count, and then the reasons behind the unreachable domains, the content-filter rejections and the screenshot failures, followed by the classifier's verdicts. To see the whole pipeline, run it on all four VMs for the same day.

#### What is logged at each stage

Until December 1, 2026 most drops left no reason. That day's change added the reasons below. For earlier days, the funnel report counts those drops as "not recorded".

| Stage | Where it is recorded | What the record says |
|---|---|---|
| Feed | broker: src/hourly_reports/hourly_report.log | Messages received each hour |
| Keyword filter | broker: logs/`<YYMMDD>`/filter_counts.txt | Every 10 minutes, per filter: certificates, names checked, passed, duplicates, sent (new December 1) |
| | broker: logs/`<YYMMDD>`/failed_url_filter_sample.txt | 1 in 10,000 of the names that failed (new December 1) |
| | broker: passed_url_filter.txt, deduped.txt, sent.txt | Every name that matched, was a recent duplicate, or was sent |
| Queue cap | nowhere, per name | Estimate it as described below |
| Fetch | worker: unavailable.txt | Every unreachable domain with its reason: dns, refused, timeout, tls, reset, empty_reply, http_<status>, under_20_words, parse_error (reasons new December 1) |
| | worker: short_html_text.txt | Domains with under 300 bytes of page text, with their size |
| HTML content filter | worker: html_filter_reasons.txt | Every rejection with its reason: missing_<word groups>, no_hyip_phrase, or excluded:<words> (new December 1) |
| Screenshot | worker: errors.txt, lines with ,screenshot, | The browser's error for every failed screenshot (new December 1) |
| OCR | worker: short_ocr_text.txt, errors.txt | Under 300 bytes of OCR text, with its size; OCR errors |
| Filter after OCR | worker: ocr_filter_reasons.txt | Same reasons as the HTML filter (new December 1) |
| Classifier | worker: ollama_verdicts.txt, ollama_escalations.txt, openai_usage.txt, llm_scams.txt, llm_rejected.txt, needs_retry.txt | Every verdict, escalation, confirmation and rejection |
| Enrichment and copy | worker: errors.txt, rsync-failure.txt | Failed WHOIS, IP and IOC lookups; failed copies |
| Crawler | worker: authentication_crawling/logs/logfile.log, hyip_evidence_`<domain>`.json | Every step on every site, and the verdict with its reasons |

In the worker logs each line starts with a time and the instance's screen number, separated by tabs, so in the reason files the domain is the third tab-separated field and the reason the fourth.

#### Keyword filter and incubation (broker)

How many names were checked, matched and sent today, and a sample of what failed:

```
cd /home/ubuntu/crimson/src/logs/$(TZ=America/New_York date +%y%m%d)
awk '{for (i=1;i<=NF;i++) if (split($i,a,"=")==2 && a[1]!="pid" && a[1]!="seconds") s[a[1]]+=a[2]}
     END {for (k in s) print k, s[k]}' filter_counts.txt
shuf -n 20 failed_url_filter_sample.txt
```

Whether one name would pass the keyword filter, and why not:

```
cd /home/ubuntu/crimson/src
python3 - crypto-yield-invest.com <<'PY'
import sys, utils.keyword_utils as k
print(sys.argv[1], k.match_domain_name_with_keywords(sys.argv[1]))
PY
grep -c 'crypto-yield-invest.com' logs/*/passed_url_filter.txt logs/*/deduped.txt \
  logs/*/sent.txt
```

#### The queue cap

cryptoscams holds at most 1,000,000 names, and the workers take far fewer than the filters send, so RabbitMQ drops the oldest names. It does not record which. Estimate the number for a day from two counts: the names sent to incubation on one day (they reach cryptoscams 12 hours later) and the names the six workers took.

```
# broker: names sent to incubation on a day
wc -l < /home/ubuntu/crimson/src/logs/261130/sent.txt
# each worker: names taken from cryptoscams the same day
grep -c 'Received' /home/ubuntu/crimson/src/logs/*/261130/worker.txt
```

On November 30, 2026 the filters sent 2,596,309 names and the six instances took about 322,000, so roughly 2.3 million names, almost nine in ten, were dropped by the cap. The workers take names at random relative to their type (measured November 22), so the dropped names look like the ones checked.

#### Fetch, screenshot and filters (workers)

Why domains were unreachable today, and why pages were rejected:

```
cd /home/ubuntu/crimson/src/logs/1/$(TZ=America/New_York date +%y%m%d)
# (a file that does not exist yet just means nothing was dropped at that step today)
cut -f4 unavailable.txt 2>/dev/null | sort | uniq -c | sort -rn
cut -f4 html_filter_reasons.txt 2>/dev/null | sort | uniq -c | sort -rn | head -20
cut -f4 ocr_filter_reasons.txt 2>/dev/null | sort | uniq -c | sort -rn
grep ',screenshot,' errors.txt | cut -d, -f3 | cut -d: -f1 | sort | uniq -c | sort -rn
```

What happened to one domain, from the first Received line to its outcome:

```
cd /home/ubuntu/crimson/src
grep -hs 'example-domain.com' logs/*/*/worker.txt logs/*/*/unavailable.txt \
  logs/*/*/html_filter_reasons.txt \
  logs/*/*/ocr_filter_reasons.txt logs/*/*/errors.txt logs/*/*/ollama_verdicts.txt \
    logs/*/*/llm_scams.txt
```

Run one domain through the fetch and the HTML filter again, as the worker would. This writes its log lines to logs/debug/ instead of an instance's folder; delete that folder afterwards.

```
cd /home/ubuntu/crimson/src
python3 - example-domain.com <<'PY'
import sys
domain = sys.argv[1]
sys.argv = ['recv.py', 'debug', '1']
import recv
page = recv.is_domain_available(domain, 'debug')
if not page:
    print('unreachable:', open('logs/debug/debug/unavailable.txt').read().split()[-1])
else:
    html = page[1]
    text = recv.sanitize_text(recv.extract_dom_text(html))
    title = recv.extract_title(html)
    print('text bytes:', len(text.encode()), '| title:', title)
    print('HTML filter:', recv.content_filter_reason(text, title, domain) or 'passes')
PY
rm -rf logs/debug
```

Take the screenshot by hand to see what the browser sees:

```
chromium-browser --headless=new --no-sandbox --disable-gpu --window-size=1024,768 \
  --screenshot=$HOME/check.png https://example-domain.com
tesseract $HOME/check.png - | head -40
```

#### Classifier (workers)

What the local model answered today, how often it escalated, and what OpenAI decided:

```
cd /home/ubuntu/crimson/src/logs/1/$(TZ=America/New_York date +%y%m%d)
cut -f3 ollama_verdicts.txt | cut -d, -f3 | sort | uniq -c
# reasons
cut -f3 ollama_verdicts.txt | cut -d, -f5- | sort | uniq -c | sort -rn | head
wc -l ollama_escalations.txt openai_usage.txt llm_scams.txt
# which model confirmed
grep -h 'Confirmed Scam' llm_scams.txt | grep -oE '\[[^]]+\]' | sort | uniq -c
```

#### Crawler (workers)

How the last passes went, site by site:

```
cd /home/ubuntu/crimson/src/authentication_crawling
grep -E 'HYIP verdict|Crawl pass finished' logs/logfile.log | tail -n 40
grep -oE 'HYIP verdict: [A-Za-z]+' logs/logfile.log | sort | uniq -c
python3 -m json.tool hyip_evidence_example-domain.com.json | head -80
```

#### What is still not logged, and the plan for it

- The queue cap drops names without a record. RabbitMQ can dead-letter the messages a full queue drops, so the next step is a dead-letter route from cryptoscams to a small capped "dropped" queue, read by a counter that writes a daily total and a sample. That changes the broker's queue setup and needs a planned restart, so it is left for the owners.
- Names that fail the keyword filter are counted and sampled, not listed: listing them would be hundreds of millions of lines a day.
- The time each stage takes is logged (time_availability.txt, time_screenshot.txt, time_OCR.txt), but not in the funnel report yet.
- The reasons start on December 1, 2026. Earlier days can only be measured by re-fetching samples of their domains, as the October and November 2026 measurements in How Crimson differs from the original were.

### Everyday tasks

Deploy a code change. Make the change in the repository first and push it. On VMs built with the install scripts, pull and re-run the script; it copies the files and restarts the services that use them. The live VMs were not built that way. On them, keep a backup of each file you replace, copy the new file into place, and restart the services that run it:

```
cd /home/ubuntu/crimson/src
cp recv.py recv.py.bak-$(date +%F)-before-my-change
# copy the new recv.py into place, then:
sudo systemctl restart crimson-worker@1.service crimson-worker@1-2.service
```

| Changed file | Restart |
|---|---|
| broker/listen.py | crimson-listener.service |
| broker/send.py, broker/utils/keyword_utils.py | crimson-filter@1.service and crimson-filter@2.service |
| worker/recv.py, worker/utils/screenshot.py | both crimson-worker instances on each worker VM |
| worker/crawler/* | nothing; the next crawler pass uses the new files |
| any systemd unit or drop-in | sudo systemctl daemon-reload, then restart that unit |

Reboot a VM. Reboot the broker first. Its listener and filters start with RabbitMQ. After any broker outage or reboot, restart every worker instance: a worker that lost the broker can sit on a dead connection and stop taking work. Rebooting a worker needs nothing special; its units start at boot. Run the daily health check afterwards.

```
# On each worker, after the broker is back
sudo systemctl restart 'crimson-worker@*.service'
```

Add or remove a worker instance. Instance names must be unique across all VMs. Keep two per worker VM: four made Ollama time out. Use sudo systemctl enable --now crimson-worker@1-3.service to add one, and sudo systemctl disable --now with the same name to remove it.

Change a secret. Edit the settings file on every VM that uses the value, then:

- RABBITMQ_PASS: run sudo rabbitmqctl change_password with the account name and the new password on the broker, then restart the filters and every worker instance.
- OPENAI_API_KEY or OPENAI_MODEL: restart the worker instances.
- BROKER_IP: restart the worker instances; the archive job reads it on its next run.
- CERTSTREAM_URL: restart crimson-listener.service on the broker.
- MAILINATOR_DOMAIN, MAILINATOR_API_KEY, the crawler passwords, or the Scam Busters values: nothing to restart; the next crawler pass reads them.

Run a crawler pass now. sudo systemctl start crimson-crawler.service runs a full pass, including the Scam Busters submission, and uses that day's Mailinator budget. For a single test site, use the --url option (Phase 6, Step 4).

Skip the 12-hour incubation for a test. Run test_pipeline.py on the broker, with --domain for a chosen domain (Phase 3, Step 5).

Follow one domain. Search the worker logs and the results:

```
cd /home/ubuntu/crimson/src
grep -rls 'example.com' logs/*/*/ results/ | head
```

Free disk space. See Maintenance and data retention.

Run the archive job now. On a worker, sudo systemctl start --no-block crimson-archive.service runs the daily copy and packages whatever is due, with the same memory limit and priority as the timer's runs; follow it with sudo journalctl -fu crimson-archive.service. If a run is already going, the new one waits for it to finish. To retry a single package, give the month and its name; systemd-run applies the same limits:

```
sudo systemd-run --unit=crimson-archive-manual --uid=ubuntu \
  -p MemoryMax=4G -p Nice=10 \
  -p EnvironmentFile=-/home/ubuntu/.crimson_env.systemd \
  -p WorkingDirectory=/home/ubuntu/crimson/src \
  /usr/bin/python3 /home/ubuntu/crimson/src/crimson_archive.py \
  archive --month 2026-11 --only 1-2
sudo journalctl -fu crimson-archive-manual
```

If systemd says the unit already exists, an earlier manual run failed: sudo systemctl reset-failed crimson-archive-manual, then start it again. A month is packaged only once its package day has come (VM2 and VM3 read theirs from the unit's drop-in; a run started by systemd-run as above uses 2 unless you add -p Environment=CRIMSON_ARCHIVE_PACKAGE_DAY=3).

Get a file back from a packaged month. On the broker, find it in the month's manifests and extract it outside the archive folder (see "The archive" for turning a WebP back into a PNG):

```
cd /home/ubuntu/storage/crimson-archive/packages/2026-11
grep -l example.com *.manifest.tsv                    # which package holds it
grep example.com 1-2.manifest.tsv | cut -f 2,6        # original path, name in the package
mkdir -p ~/restore
tar -xf 1-2.tar -C ~/restore data/1-2/check/261125/example.com/full_page.webp
```

### Maintenance and data retention

Since December 5, 2026 Crimson keeps everything, in one place: the archive on the broker's 200 GB disk (see "The archive" below). Each worker and the broker's system disk hold only the current month, plus the month before until it is packaged (on the 2nd on VM1 and the broker, the 3rd on VM2, the 4th on VM3). Other automatic limits:

- The broker's systemd journal is capped at 200 MB by /etc/systemd/journald.conf.d/crimson-size.conf (in the repository as broker/systemd/journald.conf.d/crimson-size.conf). The workers' journals have no cap.
- The hourly reports keep 7 days.
- recv.py deletes a page's screenshots when the page is rejected.
- Leftover Chromium temporary files are deleted after an hour.

What a VM holds, and where it goes:

| Where | What | Size | Archived |
|---|---|---|---|
| Worker: crimson/src/data/`<SYSNO>`/check | Evidence screenshots of confirmed sites | VM1's four instances: 1.2 GB for October 2026, 4.1 GB for November | Copied live after each confirmed site; packaged monthly |
| Worker: crimson/src/data/`<SYSNO>`/screenshots | The same screenshots again (check/ is a copy of them), plus the few whose copy to check/ never happened because the worker timed out | about the same as check/ | Copies are not stored twice; the others are copied daily; packaged monthly |
| Worker: crimson/src/results/`<SYSNO>` | One JSON record per confirmed site | 4 MB in October, 9 to 11 MB in November, per VM | Copied live; packaged monthly |
| Worker: crimson/src/logs | Daily logs of each instance | about 150 MB in October, 390 MB in November, per VM | Copied the next day; packaged monthly |
| Worker: crimson/src/authentication_crawling | The crawler's saved pages, screenshots and evidence, and its progress files | about 2 GB per VM by December | Copied daily; finished months packaged; progress files stay |
| Broker: crimson/src/logs/`<YYMMDD>` | The filters' passed_url_filter, deduped and sent lists | about 220 MB a day | Packaged monthly onto the archive disk |
| Broker: crimson/src/sender-logs | The listener's log, rotated daily | 7 files from November 2026, 150 MB in all; most of it from November 14 and 15 (69 MB each) | Rotated files packaged monthly |
| Worker: systemd journal | Service output | about 4 GB on each worker | Not archived; no cap |

On December 1 the broker's system disk was 75% full (8.1 GB free), VM1's 85%, VM2's 70% and VM3's 69%. From November 27 to 29, 2026 the broker ran out of room, RabbitMQ's disk alarm stopped all publishing, and no new domains entered the pipeline until space was freed by hand. On December 4 the 18 GB of collected results moved from the broker's system disk to the archive disk. On December 5, after October and November were packaged, VM1 went from 91% full (5.8 GB free) to 69% (19 GB free), VM2 was at 59% and VM3 at 56%; the archive disk held 14 GB of packages, 11% of it.

If a disk fills before its package day anyway:

```
# Any VM: shrink the systemd journal to 200 MB
sudo journalctl --vacuum-size=200M
# Broker, as a last resort: the filters' daily logs older than 7 days. These are not
# archived yet, so this loses them.
find /home/ubuntu/crimson/src/logs -mindepth 1 -maxdepth 1 -type d -mtime +7 \
  -exec rm -r {} +
```

Other maintenance:

- Security updates install automatically on all four VMs (unattended-upgrades). An update to rabbitmq-server restarts it, and the listener and filters restart with it.
- snapd checks for Chromium updates four times a day and installs them. On November 5, 2026 an update broke every screenshot on VM3 (see the Incident playbook). Check screenshots after a Chromium update. Holding Chromium's updates with sudo snap refresh --hold chromium is an option for the owners to consider.
- Ollama, the model, and the Python packages are pinned. Upgrade them on purpose, one VM at a time, and compare that VM's verdicts and escalations with the others for a day.
- The VMs' clocks and the crawler timers run on UTC. Times written inside recv.py's logs are a fixed UTC-5, while the log folders are named by New York date, so in summer the folder date and the times inside it differ by an hour.

### The archive

Crimson's archive is the broker's 200 GB disk, mounted at /home/ubuntu/storage (set up in Phase 5, Step 1). Everything Crimson keeps ends up in /home/ubuntu/storage/crimson-archive:

| Folder | What | Written by |
|---|---|---|
| results/`<SYSNO>`/ | results.log.`<YYMMDD>`: one JSON record per confirmed site | recv.py after each confirmed site; crimson_archive.py re-sends finished days |
| data/`<SYSNO>`/check/`<YYMMDD>`/ | Evidence screenshots of confirmed sites | the same |
| data/`<SYSNO>`/screenshots-only/`<YYMMDD>`/ | Screenshots of confirmed sites that never reached check/ (the worker timed out before copying them) | crimson_archive.py, daily |
| logs/`<SYSNO>`/`<YYMMDD>`/ | The workers' daily logs | crimson_archive.py, the day after |
| logs/vmlogs-`<host>`/`<YYMMDD>`/ | A worker's logs outside any instance: VM1's send.py logs of October 1 to 4, 2026 | crimson_archive.py, daily |
| crawler/`<host>`/ | Each worker's crawler folder without its code: saved pages, screenshots, evidence, wallets.csv and the progress files | crimson_archive.py, daily |
| packages/`<YYYY-MM>`/ | One package per instance, crawler and set of logs for each finished month, each with its manifest and its .verified and .dropped records | crimson_archive.py and archive_broker.py, monthly |
| wallets/ | Copies of the workers' wallets.csv made by hand in October and November 2026 | |

How a month is archived. crimson_archive.py runs on each worker from crimson-archive.timer, every day between 16:00 and 17:00 UTC, after the day's crawler passes:

1. Every day it copies the finished days listed above, so nothing exists only on a worker for more than about a day and a half.
2. From the worker's package day (the 2nd of a month on VM1, the 3rd on VM2, the 4th on VM3; install-worker.sh --package-day), it packages every finished month still on the worker, so the broker receives and checks one worker's packages a day: one package per instance (for example 1-2), one for the crawler (crawler-james-crimson-1) and one for logs outside any instance. Screenshots become lossless WebP, which is decoded again and compared pixel for pixel with the PNG before it is used; a page taller or wider than 16,383 pixels, which WebP cannot hold, stays PNG. Conversions run side by side only while their memory fits a 3 GB budget (about 100 MB plus 36 bytes per pixel each); a page too big to convert within it on its own stays PNG too. Text is compressed with zstd. Screenshots in screenshots/ that are byte-identical to their check/ copy are listed but stored once. The package's manifest (MANIFEST.tsv) lists every original file with its size, time and SHA-256.
3. It uploads the package to packages/`<YYYY-MM>`/ and asks the broker to check it (archive_broker.py verify). The broker confirms that the upload is intact, that every original in the manifest matches the broker's own daily copy byte for byte, that every compressed file decompresses to the original, that every WebP decodes to the original pixels, and that 20 of its daily PNG copies, picked at random, decode to the same pixels. It then writes `<name>`.verified.
4. Only then does the worker delete that month's files, and the broker delete its daily copies of them (`<name>`.dropped). From then on the package is the archive's only copy of that month.
5. A failure stops that package before anything is deleted, and the next day's run tries again.

The broker packages its own logs the same way: crimson-archive-broker-logs.timer runs every day between 18:30 and 19:00 UTC and, from the 2nd, packages the month before (src/logs/`<YYMMDD>`/ and the rotated src/sender-logs/*.log.`<date>` files) into packages/`<YYYY-MM>`/broker-logs.tar, checks it and deletes those files from the system disk. One check runs at a time on the broker; the others wait.

When the crawler's output of a month leaves a worker, build_wallets.py keeps that month's rows in wallets.csv: a row whose saved page no longer exists is carried forward unchanged.

To check it:

```
# Broker: every package and its state (uploaded, verified or dropped)
python3 /home/ubuntu/crimson/src/archive_broker.py list
# Worker: the last runs
sudo journalctl -u crimson-archive.service --since -2d --no-pager -o cat | tail -n 40
# Worker: what a run would do, changing nothing
cd /home/ubuntu/crimson/src && python3 crimson_archive.py archive --dry-run
```

When a run fails, the journal says why:

- "the daily copy failed": the broker could not be reached, or the archive disk is not mounted on it. Nothing is packaged that day.
- "the broker did not verify the package": the lines before it name each file that did not match, usually a daily copy that is missing on the broker. `python3 crimson_archive.py copy` re-sends the finished days; the next run builds and checks the package again.
- "not enough free space here to build it": building needs free space on the worker of about 90% of the month's size, plus 512 MB.
- "could not read the package state from the broker", "upload failed" or "could not fetch the verified manifest": the worker could not reach the broker, or the archive disk is not mounted there (the broker's own answer follows the message). Nothing is deleted, and the next run tries again.
- "the broker could not drop its daily copies (they stay; nothing is lost)": the worker has already deleted its files, so its later runs no longer see that month and will not ask again. The broker keeps both the package and its daily copies of that month, which takes the space twice, and the package stays "verified" in archive_broker.py list. Once the cause is fixed, drop them by hand on the broker: python3 /home/ubuntu/crimson/src/archive_broker.py drop 2026-11 1-2.
- "N file(s) changed since packaging and were kept": files of a finished month changed between packaging and deleting, so they are in no package; later runs report them as "already archived; these N file(s) of that month stay here (check them by hand)". Copy them into the archive beside the packages (the command below), then delete them on the worker.
- On the broker, "note: N daily cop(ies) changed since the check and were kept beside the package": a worker re-sent a file after the check. The newer copy stays in its daily folder; compare it with the package by hand.
- "the crawler is running; its output is packaged on a later run" (or "has started"): normal. The crawler's month is packaged on the next day's run.
- "error: ...; nothing deleted for this package": an unexpected error, named in the message. The other packages go ahead, and the next run tries this one again.
- systemctl shows Result=oom-kill: the job passed its MemoryMax=4G while converting screenshots, and nothing was deleted. On December 5, 2026 six large November pages at once did this on VM1 and VM2, before the memory budget existed. `sudo journalctl -k | grep -i oom` shows the size of the process that was killed; the budget is CONVERT_BUDGET in crimson_archive.py.

To copy files that changed after packaging into the archive (here one results log of instance 1-2), run this on the worker. It uses the job's own known_hosts, because the workers' shared one holds the broker's old key:

```
cd /home/ubuntu/crimson/src
KH=/home/ubuntu/crimson/src/archive_state/known_hosts
rsync -a --relative --mkpath -e "ssh -o UserKnownHostsFile=$KH" \
  results/1-2/results.log.261130 \
  ubuntu@<BROKER_IP>:/home/ubuntu/storage/crimson-archive/late/2026-11/
```

To read a package on any machine with tar, zstd and Python with Pillow:

```
mkdir out && tar -xf 1-2.tar -C out
zstd -d out/results/1-2/results.log.261015.zst          # text: byte-identical to the original
python3 -c 'import sys; from PIL import Image; Image.open(sys.argv[1]).save(sys.argv[2])' \
  out/data/1-2/check/261015/example.com/full_page.webp full_page.png
```

A PNG saved from the WebP has exactly the original pixels, but it is not byte-identical to the original file, because PNG compression varies; the manifest's pixels column holds the SHA-256 of the original pixels. Rows of kind screenshot-dup name, in their twin column, the check/ file with the same content.

### Backups

There are no automatic backups. Within the current month, a worker's results have two copies, on the worker and in the archive. Once a month is packaged, its package on the broker's archive disk is the only copy, so losing that disk loses every finished month. The project owner kept copies on a laptop. Where backups should live, how often they are taken, and how long they are kept are for the owners to decide. This is what is worth keeping:

| Data | Where | Why | Size |
|---|---|---|---|
| Settings files | /home/ubuntu/.crimson_env.systemd on each VM | Needed to rebuild. They hold secrets, so store them privately. | a few hundred bytes each |
| Monthly packages | /home/ubuntu/storage/crimson-archive/packages on the broker | The only copy of every finished month: results, evidence, logs and crawler output | |
| The current month | /home/ubuntu/storage/crimson-archive (everything except packages) on the broker | Also on the workers until it is packaged | |
| Submission records | scambusters_submitted.csv and scambusters_review.csv in each worker's crimson/src/authentication_crawling (also copied daily to the archive's crawler/`<host>`/) | Stop the crawler from reporting sites again | small |
| Crawler progress | urls.txt, fed_domains.txt, crawled_urls.txt and mailinator_usage.json in the same folder (also in the archive) | Let the crawler resume | small |
| Hand labels and reporting batches | The project owner's working copy (vm-results) | History of labelling and reports made by hand | small |

To copy the archive to a machine with SSH access to the broker (packages, once copied, never change, so later runs copy only new months):

```
rsync -az --partial \
  ubuntu@<BROKER_IP>:/home/ubuntu/storage/crimson-archive/ \
  ./crimson-backup/crimson-archive/
```

In November 2026, large copies from the project owner's PC to the VMs over the university VPN kept resetting after a few megabytes. rsync's --partial lets a re-run pick up where it stopped; that has not been tested on this link. To restore, put the files back in the same places before starting the services, and put the crawler's files back before its first pass.

### Incident playbook

Each entry gives the symptom, the cause when it is known, and the fix, with the dates it was seen. For any of these, e-mail the VM administrator.

Broker disk full; RabbitMQ disk alarm (November 27–29, 2026). The listener and filters stay active but nothing moves. urls holds steady, the hourly report drops toward zero, and the filters restart about every 30 minutes with PRECONDITION_FAILED, because each one waits on a blocked publish while holding a message. sudo rabbitmq-diagnostics -q alarms lists the disk alarm. Free space (see Maintenance and data retention). The alarm clears by itself once more than 3 GB is free.

Broker storage stall (October 16, October 26 and November 10, 2026). SSH answers slowly or not at all, rabbitmqctl list_queues times out, processes wait on disk (state D in ps), and journald is killed by its watchdog. The workers sit idle. The cause is not known. The VM administrator has to hard-reset the VM; a normal reboot can hang. Then check the next entry and restart the workers.

RabbitMQ will not start after a crash: vhost '/' is down (October 17 and November 16, 2026). The filters and workers restart over and over with "vhost '/' is down", and the RabbitMQ log shows badarg in binary_to_term or a function_clause in parse_segment_entries. A queue file was damaged in the stall. Stop RabbitMQ, move the damaged files out of /var/lib/rabbitmq/mnesia/ (each queue's folder has a .queue_name file naming its queue), and start it again. On November 16 there were two damaged files: a message-store file (.rdq) and a cryptoscams index segment (.idx) ending in a run of zero bytes. Check every queue file for zero tails before restarting so one restart is enough. The messages in the moved files are lost.

Listener running but not publishing (October 22, 2026). RabbitMQ dropped the listener's connection after a disk stall, and listen.py does not reconnect to RabbitMQ by itself. Every message logged "Error publishing message to RabbitMQ: Channel is closed", and the log grew by about 10 GB a day. Since October 24, crimson-listener-health.timer restarts the listener within a minute when this happens. By hand: sudo systemctl restart crimson-listener.service.

Feed quiet (October 24, 2026). The listener is active but the hourly count falls to zero and the listener has no connection to the feed. Restart the listener. If it still gets nothing, the feed itself may be down; e-mail the VM administrator, who runs it.

Workers idle after a broker outage (October 12–13, 2026). The workers keep a dead connection and take no more work, even after the broker is back. Restart every worker instance.

Hung pages and leftover Chrome (October 18–27, 2026; fixed October 27). A page whose screenshot hangs used to hold a worker for about 19 minutes. RabbitMQ then dropped the worker for missed heartbeats and gave the page to the next worker, and the hung Chrome kept running. Since October 27 the 300-second limit is enforced and a hung Chrome is killed. If a Chrome process with parent PID 1 still shows up at high CPU, restarting the worker does not remove it, because snap Chromium runs outside the worker's service. Find its scope with cat /proc/<pid>/cgroup and stop it as ubuntu with systemctl --user stop snap.chromium.chromedriver-<uuid>.scope.

Every screenshot fails after a Chromium update (VM3, November 5–6, 2026). Every reachable domain ends "screenshot failure." within about a second, no site is confirmed, and errors.txt shows nothing because the screenshot helper swallows the error. Count the outcomes in worker.txt to see it. A snap update had rebuilt Chromium's mount namespace without its GPU wrapper. Fix it with sudo /usr/lib/snapd/snap-discard-ns chromium, then test with chromium-browser --headless=new --no-sandbox --disable-gpu --screenshot=$HOME/t.png https://example.com.

A worker at 100% CPU, with most pages "unreachable" (VM3, October 11 and 15, 2026; fixed October 16). A page with an unclosed abbr tag made html2text's state grow without end. Restart the worker if anything like it appears.

Ollama times out and most pages escalate (October 18–20, 2026). Four recv.py copies per VM made Ollama several times slower, and requests failed at the 90-second limit. Keep two copies per VM and check the CPU flags (Phase 4, Step 0). sudo journalctl -u ollama shows the failed requests.

A worker VM stops answering (VM2, October 27–28, 2026). Ping works but SSH sends no banner, or refuses with "Exceeded MaxStartups", and cryptoscams drops to four consumers. The cause was not found. The VM administrator hard-reset the VM.

Crawler pass ends in a timeout (VM1, November 20–22, 2026; fixed November 23). iocs_searcher.sh ran for an hour on one 11 MB page and the unit's stop timeout killed it. It now searches only the address formats that are reported, with a time limit per file. Check sudo journalctl -u crimson-crawler.service for the result of each pass.

Sign-ups not confirmed: Mailinator budget used up. The crawler's log shows the Mailinator budget reached, and sign-ups wait unconfirmed. The account allows 60 message reads a day across the website and the API, and every read through the API counts twice; the three VMs share it. The budgets reset at 00:00 UTC. Avoid opening the private team inbox in the web interface on crawl days, since that spends the same budget.

Archive disk not mounted after a broker reboot (not seen yet; possible since December 2026). The broker boots without its second disk, because fstab marks it nofail. Every worker's copy then fails with "Operation not permitted", since the empty mount point underneath is immutable; the workers' archive job logs "daily copy FAILED" and packages nothing, and the broker's says "the archive disk is not mounted". Nothing is lost: a worker deletes nothing until the broker has checked a package. findmnt /home/ubuntu/storage prints nothing. Try sudo mount /home/ubuntu/storage; if the disk is missing (lsblk does not list it), e-mail the VM administrator. Once it is back, the next confirmed site and the next daily run catch up every missed copy.

Results not copied to the broker. rsync-failure.txt appears in the worker's dated log folder. Check the SSH key and the broker's disk space. Since the broker's host key changed in mid-October 2026, the workers log "REMOTE HOST IDENTIFICATION HAS CHANGED" on every copy; the copies still work because recv.py skips host key checking. Replace the old key in each worker's known_hosts once the new one is verified.

### Outages, escalation and recovery

- The operator checks the VMs every day with the Daily health check and e-mails the VM administrator about any outage straight away.
- The aim is to have Crimson running again within one day. Missing sites during an outage is acceptable: Crimson's job is to report what it finds, not to collect a complete data set.
- The VM administrator decides whether a broken VM is repaired or rebuilt, and is told whenever Crimson is down or being rebuilt.
- To rebuild, follow Rebuild from scratch.

After any repair or rebuild, confirm that:

1. The broker's units are active, urls has 2 consumers, and incubation_queue is growing (Phases 1 and 2).
2. cryptoscams has 6 consumers, and each worker's worker.txt is gaining Done lines (Phase 3).
3. ollama_verdicts.txt is growing, and about one verdict in eight is escalated (Phase 4).
4. A new confirmed site reaches the broker's archive, /home/ubuntu/storage/crimson-archive (Phase 5).
5. Each crawler timer shows its slot, and the next pass ends with "Crawl pass finished" and adds rows to scambusters_submitted.csv (Phase 6).
6. The VM administrator knows Crimson is back.

## Reference

### Inventory and versions

Checked over SSH on November 29 and December 1, 2026.

| VM | Address | Role | Size | Software |
|---|---|---|---|---|
| James-RabbitMQ | `<BROKER_IP>` | Broker | 2 vCPUs, 5.9 GB RAM, 31 GB disk | Ubuntu 22.04.5, Python 3.10.12, RabbitMQ 3.9.27 on Erlang 24.2.1 |
| james-crimson-1 | `<VM1_IP>` | Worker, instances 1 and 1-2, crawler at 03:00 UTC | 8 vCPUs, 19 GB RAM, 58 GB disk | Ubuntu 22.04.5, Python 3.10.12, Ollama 0.30.8 |
| james-crimson-2 | `<VM2_IP>` | Worker, instances 2 and 2-2, crawler at 08:00 UTC | 8 vCPUs, 19 GB RAM, 58 GB disk | Ubuntu 22.04.5, Python 3.10.12, Ollama 0.31.1 |
| james-crimson-3 | `<VM3_IP>` | Worker, instances 3 and 3-2, crawler at 11:00 UTC | 8 vCPUs, 19 GB RAM, 58 GB disk | Ubuntu 22.04.5, Python 3.10.12, Ollama 0.31.1 |

All three workers run llama3.2:3b (model ID a80c4f17acd5), snap Chromium 156 or 157 behind Ubuntu's chromium-browser and chromium-chromedriver packages, Tesseract 4.1.1 with English data, Xvfb 21.1.4, and rsync 3.2.7. Their virtual CPUs report as "QEMU Virtual CPU version 2.5+" and expose avx, avx2, fma and f16c. The Python packages and their versions are in broker/requirements.txt, worker/requirements.txt and worker/crawler/requirements.txt.

| Unit | VM | What it runs | At boot |
|---|---|---|---|
| rabbitmq-server.service | Broker | RabbitMQ, with the crimson-start-timeout.conf drop-in | enabled |
| crimson-listener.service | Broker | listen.py | enabled |
| crimson-listener-health.timer | Broker | crimson-listener-health.sh every minute | enabled |
| crimson-filter@1.service, crimson-filter@2.service | Broker | send.py | enabled |
| crimson-worker@`<name>`.service | Workers | recv.py `<name>` 1 | enabled, two per VM |
| ollama.service | Workers | Ollama, with the 90-prompt-cache.conf drop-in | enabled |
| crimson-chromium-tmp-clean.timer | Workers | removes old Chromium temporary files every 15 minutes | enabled |
| crimson-crawler.timer | Workers | crimson-crawler.service once a day at the VM's slot | enabled after commissioning |
| crimson-archive.timer | Workers | crimson_archive.py archive, daily 16:00-17:00 UTC: copies finished days to the archive, packages finished months | enabled |
| crimson-archive-broker-logs.timer | Broker | archive_broker.py broker-logs, daily 18:30-19:00 UTC: packages the broker's logs of finished months | enabled |

### Outside services

| Service | Used by | How | Limits | If it fails |
|---|---|---|---|---|
| CertStream feed | listen.py on the broker | WebSocket to `ws://<CERTSTREAM_IP>:8080/` | | No new domains. The workers keep draining cryptoscams. E-mail the VM administrator. |
| Websites being checked | recv.py and the crawler | HTTPS | | That site is skipped. |
| OpenAI API | recv.py | HTTPS, gpt-4o-mini | Paid per token | Pages the local model was unsure of go to needs_retry.txt. Confident local verdicts continue. |
| WHOIS servers | recv.py | TCP 43 | | The result records the creation date as NotFound. |
| ip-api.com | recv.py | HTTP, free endpoint | Rate-limited | The result records no IP information. |
| Mailinator | the crawler | HTTPS API to the account's private domain | 120 message reads and 240 API calls a day for the whole account (Verified Pro+); Crimson uses at most 90 and 210, split across the three VMs | Sign-ups cannot be confirmed until 00:00 UTC. |
| Scam Busters Google Form | submit_scambusters.py | HTTPS | | Failed posts are not recorded as sent, and the next pass retries them. |
| GitHub, PyPI, Ubuntu mirrors, the Ollama installer and model registry | the install scripts | HTTPS | | A rebuild cannot finish. |

### Settings file

Every VM has /home/ubuntu/.crimson_env.systemd, made from deploy/crimson.env.example and readable only by ubuntu. The scripts read it through crimson_settings.py (listen.py through its unit); no value is written in the code.

| Setting | VMs | Used by |
|---|---|---|
| RABBITMQ_USER, RABBITMQ_PASS | all | the filters and workers log in to RabbitMQ with them; install-broker.sh creates the account |
| CERTSTREAM_URL | broker | listen.py |
| BROKER_IP | workers | recv.py (RabbitMQ and the rsync target) and crimson_archive.py |
| OPENAI_API_KEY, OPENAI_MODEL | workers | recv.py's fallback classifier |
| MAILINATOR_DOMAIN, MAILINATOR_API_KEY | workers | crawler_script.py |
| CRAWLER_PASSWORD, CRAWLER_PASSWORD_ALT, CRAWLER_SECOND_SECRET | workers | crawler_script.py: what the crawler types into sign-up forms |
| SCAMBUSTERS_FORM_ID, SCAMBUSTERS_REPORTER, SCAMBUSTERS_TEAM | workers | submit_scambusters.py |

The crawler's daily budgets (CRAWL_SITE_LIMIT=100, MAILINATOR_API_CALLS_PER_DAY=70, MAILINATOR_READS_PER_DAY=30, and the account-wide MAILINATOR_ACCOUNT_READS_PER_DAY=90) are set in crimson-crawler.service itself.

### Logs and output files

Folder dates are New York dates (`<YYMMDD>`). Times inside recv.py's logs are a fixed UTC-5.

| File | VM | Contents |
|---|---|---|
| crimson/src/sender-logs/websocket_listener.log | Broker | listen.py: connections, reconnects, publish errors. Kept 7 days. |
| crimson/src/sender-logs/send.log | Broker | send.py errors. Kept 7 days. |
| crimson/src/hourly_reports/hourly_report.log | Broker | Messages received from the feed each hour. Kept 7 days. |
| crimson/src/logs/`<YYMMDD>`/passed_url_filter.txt, deduped.txt, sent.txt | Broker | Names that matched, were dropped as recent duplicates, and were sent to incubation |
| /var/log/rabbitmq/ | Broker | RabbitMQ's own log: connections, heartbeat drops, alarms |
| /home/ubuntu/storage/crimson-archive/results/`<SYSNO>`/, data/`<SYSNO>`/check/ | Broker (archive disk) | Every worker's results and evidence of the current month; earlier months are in packages/ (see “The archive”) |
| crimson/src/logs/`<SYSNO>`/`<YYMMDD>`/worker.txt | Workers | One Received and one Done line per domain, with the outcome. A domain the instance took within its last 1,000 names gets a "[x] Dup" line instead of a Done line and is skipped. |
| errors.txt, needs_retry.txt, exit.txt | Workers | Errors, pages to look at again, why recv.py stopped |
| short_html_text.txt, short_ocr_text.txt, content_excluded_html.txt, content_excluded.txt | Workers | Pages dropped by screening, and why |
| ollama_verdicts.txt, ollama_escalations.txt, openai_usage.txt | Workers | Every local verdict, the pages sent to OpenAI, and OpenAI's token use |
| llm_scams.txt, llm_rejected.txt | Workers | Confirmed and rejected pages |
| rsync-failure.txt | Workers | Failed copies to the broker |
| crimson/src/results/`<SYSNO>`/results.log.`<YYMMDD>` | Workers | One JSON record per confirmed site |
| crimson/src/authentication_crawling/logs/logfile.log | Workers | The crawler's log |
| hyip_evidence_`<domain>`.json, https_`<page>`/ | Workers | What the crawler saw on each site, and the pages it saved |
| iocs_results, iocs_results.log, iocs_timeouts.log, wallets.csv | Workers | Indicators found in the saved pages, and the wallet list |
| scambusters_submitted.csv, scambusters_review.csv, mailinator_usage.json | Workers | Reports sent, wallets held for review, and Mailinator use per day |

### Normal numbers and capacity

Measured November 28 to December 1, 2026, with cryptoscams full:

| Measure | Value |
|---|---|
| Feed | about 6.3 million certificate messages an hour |
| URL filter, per day | about 4.0 million name matches, 1.4 million dropped as recent duplicates, 2.6 million sent to incubation |
| Worker instance, per day | about 70,000 to 72,000 domains checked and 70 to 110 sites confirmed |
| All six instances, per day | about 420,000 domains and 500 to 600 confirmed sites |
| Local verdicts, per instance per day | 66 to 121, with 6 to 17 sent to OpenAI |
| Crawler, per VM per day | one pass of 100 sites, limited to 4 hours (from December 6, 2026). The 33-site passes of November 20 to December 5 took 21 to 62 minutes, 38 to 112 seconds a site |
| Broker system disk growth | about 0.22 GB a day of filter logs (December 4), packaged onto the archive disk each month. Results and screenshots no longer land here. |
| Limits | 2 recv.py per worker VM, 90 seconds per Ollama request, 300 seconds per domain, RabbitMQ blocks publishing at 60% memory or under 3 GB free disk |

The archive, measured when October and November 2026 were packaged on December 5:

| Measure | Value |
|---|---|
| Archive disk growth during a month | about 1 GB a day of copies (results and screenshots about 0.95 GB, December 4), plus the crawler's output and the workers' logs |
| One worker instance's month | 1.8 to 2.4 GB of files, packaged to 1.2 to 1.6 GB (68% of the originals for November's six) |
| One crawler's month | 1.4 to 1.5 GB, packaged to 0.77 to 0.90 GB (57%) |
| The broker's logs | about 6.6 GB a month at 0.22 GB a day; zstd shrank a sample day 3.5 to 4 times. November's package was only 0.08 GB, because the logs before November 29 had been deleted during the disk alarm of November 27–29. |
| Packages per month | about 13 GB: November's 11.2 GB plus about 2 GB once the broker's logs are a full month |
| Packaging one month, per worker | about 1.5 hours: 15 to 18 minutes to build each package of 1.5 to 2.4 GB, 6 to 9 minutes for the broker to check it |
| Archive disk | 196 GB; 167 GB free on December 5, with 14.4 GB of packages. At about 13 GB of packages a month, and room kept for the current month's copies (about 35 GB at its end), it fills in about 10 months, around October 2027. |

### Risks and known issues

As of December 5, 2026:

- Every finished month exists only as packages on the broker's archive disk; there is no backup (see Backups). Losing that disk, or the broker with it, loses every finished month.
- At November's rate the archive disk fills in about 10 months, around October 2027 (Normal numbers and capacity). There is no retention policy yet; the owners decide what to keep or move.
- While the broker checks packages, its URL filters slow down and urls grows. On December 5, with three workers' packages arriving at once, urls reached its 1 GiB limit (680,000 names) and dropped the oldest. Since then each worker packages on its own day.
- There are no automatic backups and no alerting. Outages are found by the daily check.
- The broker is a single point of failure, and it now also holds the archive. Its storage stalled three times in October and November 2026, and the cause is not known.
- The live VMs are not Git checkouts of this repository. Changes made by hand can drift from it.
- On each worker, two backups of the crawler in src/authentication_crawling, crawler_script.py.bak-before-checkpoint-fix and crawler_script.py.bak-2026-12-05-before-settings-move, still hold the Mailinator token and the crawler's passwords in their source. The running code no longer does.
- VM2 and VM3 have both the whois and python-whois packages installed. python-whois is the one in place today; reinstalling whois would break the creation-date lookups.
- The workers' known_hosts still holds the broker's old host key.
- The install scripts, and this rebuild procedure as a whole, have not yet been run end to end on fresh VMs.
- Chromium updates itself and once broke screenshots.
- The broker drops worker connections for missed heartbeats now and then; the workers reconnect within minutes.
- The CertStream feed and the OpenAI key depend on people and accounts outside the project.
- The crawler visits live scam sites from the lab network, with throwaway accounts.

### Glossary

| Term | Meaning |
|---|---|
| HYIP | High-yield investment program: a site that takes deposits for promised regular returns. The only kind of scam Crimson reports. |
| CT log | Certificate Transparency log: a public record of every TLS certificate issued |
| CertStream | A service that streams new CT log entries over a WebSocket |
| Broker | The VM that runs RabbitMQ, the listener and the filters, and holds the central copy of results |
| Worker | A VM that runs recv.py, Ollama and the crawler |
| SYSNO | The name of one recv.py instance, such as 1 or 1-2. It appears in every output path. |
| Incubation | The 12-hour wait before a name goes to the workers |
| Escalation | A page the local model was unsure of, sent to OpenAI |
| Confirmed | A page the classifier judged an HYIP with confidence above 80 |
| Verdict A / B | The crawler's judgement: A is an HYIP, B is another kind of scam |
| IOC | Indicator of compromise: an address, e-mail, phone number or similar found in a page |
| Lazy queue | A RabbitMQ queue that keeps its messages on disk rather than in memory |
| Drop-head | RabbitMQ's policy of dropping the oldest message when a queue is full |
| Scam Busters | The Intelligence for Good initiative Crimson reports HYIPs to |

### Resources and history

- The paper: Muzammil et al., "The Poorest Man in Babylon: A Longitudinal Study of Cryptocurrency Investment Scams", WWW '25. Its code is github.com/pragseclab/Crimson.
- This repository: github.com/ja963mes/Crimson. Its history from October 2026 on was rebuilt from the backups kept during the project.
- Scam Busters, an initiative of the nonprofit Intelligence for Good. The membership links are in the private copy.

Timeline, 2026:

- Early October: the broker moves from VM1 to its own VM, and the feed changes from a self-hosted CertStream server to the external one.
- October 9: every page is screenshotted and read with OCR before classification.
- October 14: pages are fetched with curl_cffi, impersonating Chrome.
- October 18–20: four recv.py copies per worker, then back to two.
- October 24: the listener health check.
- October 27: the 300-second limit and hung-Chrome cleanup.
- Late October to mid-November: the crawler moves to SeleniumBase and gains the HYIP A/B classifier.
- November 16–18: the crawler's daily schedule and budgets are deployed, and automatic Scam Busters submission goes live.
- November 22–23: HTTPS only, the 300-byte minimum, filtering before the screenshot, and the GitHub history rebuild.
- November 27–29: the broker's disk alarm.
- November 29 to December 1: the repository and this guide are made enough to rebuild Crimson from nothing.

## Document control

- Master copy: docs/project-overview.md in the repository. The Word copy is generated from it with docs/build_word.py and a private values file that is kept outside the repository (see that script). Edit the Markdown, then rebuild the Word copy.
- Owners: the project owner until the handover, then the two supervisors (see Contacts and responsibilities).
- Review: after every successful run of the project and after any change to the VMs. The owners set the schedule after the handover.
- Rebuild test: once a semester, run the install scripts on a spare VM and follow Rebuild from scratch.
- Last checked against the live VMs: the Architecture and phase sections on November 28–29, 2026, and the Operating and Reference sections, the troubleshooting commands and Investigating the pipeline on December 1, 2026; the archive parts and the settings file on December 5, 2026.
- Distribution: the private Word copy goes to the supervisors. Keep a copy with the backups, so the guide survives if the VMs and the project owner's machines are lost.

| Date | Change |
|---|---|
| 2026-11-28 | First version of the guide |
| 2026-11-29 | Checked against the live VMs; corrections, typo fixes, consistent headings |
| 2026-11-30 | Rebuild from the repository: install scripts, settings file, repository map |
| 2026-12-01 | Contacts, working rules, operations, backups, incident playbook, reference, document control |
| 2026-12-01 | Drop-reason logging deployed; Creating the settings file, Installing with the scripts, troubleshooting commands for every phase, Investigating the pipeline, How Crimson differs from the original |
| 2026-12-05 | The archive on the broker's 200 GB disk: setup (Phase 5, Steps 1 and 6), The archive, retention and backups, daily checks, running the archive job by hand and getting files back, every failure message, the memory budget and package days, archive capacity, risks updated |
| 2026-12-05 | Addresses and secrets moved out of the code into the settings file (crimson_settings.py); the install scripts no longer fill in placeholders |
| 2026-12-05 | Mailinator budgets raised for the Verified Pro+ plan: 210 API calls and 90 read units a day for the account |
| 2026-12-05 | Crawler raised to 100 sites a pass, 300 a day for the three VMs; pass time limit 4 hours |
