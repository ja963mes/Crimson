#!/bin/bash
# Set up a Crimson worker VM (Phases 3-6: page collection, classification, enrichment and the
# authenticated crawler) on a fresh Ubuntu 22.04 VM. Run it as ubuntu from a clone of this
# repository, after the broker is up:
#
#   git clone https://github.com/ja963mes/Crimson.git /home/ubuntu/crimson-repo
#   cp /home/ubuntu/crimson-repo/deploy/crimson.env.example /home/ubuntu/.crimson_env.systemd
#   chmod 600 /home/ubuntu/.crimson_env.systemd
#   nano /home/ubuntu/.crimson_env.systemd        # the "Every VM" and "Workers" values
#   bash /home/ubuntu/crimson-repo/deploy/install-worker.sh --instances "1 1-2" --crawler-time 03:00 --package-day 2
#
#   --instances "A B ..."  recv.py instances (SYSNO) to run on this VM. Every instance on every VM
#                          needs its own name; the live VMs run "1 1-2", "2 2-2" and "3 3-2".
#   --crawler-time HH:MM   the crawler's daily UTC slot. The live VMs use 03:00, 08:00 and 11:00 so
#                          that no two passes share the Mailinator account at once. The timer is
#                          installed but NOT enabled, because every pass submits reports to Scam
#                          Busters; enable it after commissioning (printed at the end).
#   --package-day N        the day of the month (2-28) from which the archive job packages the
#                          month before; default 2. The live VMs use 2, 3 and 4, so the broker
#                          receives and checks one worker's packages a day.
#   --no-browser, --no-ollama
#                          skip Chromium or Ollama (only for containers and tests, where snaps and
#                          a 2 GB model are not available).
#
# It lays the files out the way the live workers have them (/home/ubuntu/crimson/src), fills in
# the repository's placeholders from the settings file, installs the pinned Python packages,
# Chromium, Tesseract, Xvfb, Ollama with llama3.2:3b and the systemd units, creates the SSH key the
# workers use to send results to the broker, starts the workers and the daily archive job
# (crimson-archive.timer, which copies to the broker's archive disk and packages finished months).
# Re-running it updates the deployed copies; results, logs and the crawler's progress files are
# left alone.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
ENV_FILE=/home/ubuntu/.crimson_env.systemd
APP=/home/ubuntu/crimson
SRC=$APP/src
CRAWLER=$SRC/authentication_crawling
OLLAMA_VERSION=0.31.1        # the version on VM2 and VM3 (VM1 has 0.30.8)
OLLAMA_MODEL=llama3.2:3b     # must match OLLAMA_MODEL in worker/recv.py

say() { printf '\n== %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
envget() { python3 "$REPO/deploy/envfile.py" get "$ENV_FILE" "$1"; }

INSTANCES=""; CRAWLER_TIME=""; PACKAGE_DAY=2; BROWSER=1; OLLAMA=1
while [ $# -gt 0 ]; do
    case "$1" in
        --instances) INSTANCES=$2; shift 2 ;;
        --crawler-time) CRAWLER_TIME=$2; shift 2 ;;
        --package-day) PACKAGE_DAY=$2; shift 2 ;;
        --no-browser) BROWSER=0; shift ;;
        --no-ollama) OLLAMA=0; shift ;;
        *) die "unknown option $1 (see the top of this script)" ;;
    esac
done
[ -n "$INSTANCES" ] || die 'give the recv.py instances to run, e.g. --instances "1 1-2"'
[[ "$CRAWLER_TIME" =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]] || die "give the crawler's UTC slot, e.g. --crawler-time 03:00"
[[ "$PACKAGE_DAY" =~ ^([2-9]|1[0-9]|2[0-8])$ ]] || die "--package-day must be a day from 2 to 28"

[ "$(id -un)" = ubuntu ] || die "run this as the ubuntu user (the units run as ubuntu)"
[ -f "$ENV_FILE" ] || die "$ENV_FILE is missing; copy deploy/crimson.env.example there and fill it in"
chmod 600 "$ENV_FILE"
for key in BROKER_IP RABBITMQ_USER RABBITMQ_PASS; do
    [ -n "$(envget $key)" ] || die "set $key in $ENV_FILE"
done
for key in OPENAI_API_KEY MAILINATOR_DOMAIN MAILINATOR_API_KEY CRAWLER_PASSWORD CRAWLER_PASSWORD_ALT \
           CRAWLER_SECOND_SECRET SCAMBUSTERS_FORM_ID SCAMBUSTERS_REPORTER SCAMBUSTERS_TEAM; do
    [ -n "$(envget $key)" ] || warn "$key is empty in $ENV_FILE; the step that needs it will not work until it is set and this script is re-run"
done
BROKER_IP=$(envget BROKER_IP)

say "CPU and clock"
for flag in avx avx2 fma f16c; do
    grep -qw "$flag" /proc/cpuinfo || warn "CPU flag $flag missing: Ollama will run slowly (see the guide, Phase 4 Step 0)"
done
[ "$(date +%Z)" = UTC ] || warn "the clock is not on UTC; --crawler-time is read in the VM's local time zone"

say "System packages"
sudo apt-get update -q
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q \
    python3 python3-pip python3-tz curl rsync openssh-client git zstd \
    tesseract-ocr tesseract-ocr-eng xvfb
if [ $BROWSER = 1 ]; then
    # On Ubuntu 22.04 these are wrappers that install the Chromium snap; recv.py and the crawler
    # expect /usr/bin/chromium-browser and /usr/bin/chromedriver.
    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q chromium-browser chromium-chromedriver
    /usr/bin/chromium-browser --version
    /usr/bin/chromedriver --version
fi

say "Files -> $SRC"
mkdir -p "$SRC/utils" "$CRAWLER"
install -m 0644 "$REPO"/worker/recv.py "$REPO"/worker/validate.py "$REPO"/worker/crimson_archive.py \
    "$REPO"/ops/funnel_report.py "$SRC/"
install -m 0644 "$REPO"/worker/utils/keyword_utils.py "$REPO"/worker/utils/screenshot.py \
    "$REPO"/worker/utils/merged_crypto_words.txt.gz "$REPO"/worker/utils/improved_crypto_words.txt "$SRC/utils/"
cp -r "$REPO"/worker/crawler/. "$CRAWLER/"
chmod 0644 "$CRAWLER"/*.py "$CRAWLER"/*.json
FILL="python3 $REPO/deploy/envfile.py fill $ENV_FILE"
$FILL "$SRC/recv.py" '<BROKER_IP>=BROKER_IP'
$FILL "$SRC/crimson_archive.py" '<BROKER_IP>=BROKER_IP'
$FILL "$CRAWLER/crawler_script.py" '<MAILINATOR_DOMAIN>=MAILINATOR_DOMAIN' \
    '<MAILINATOR_API_KEY>=MAILINATOR_API_KEY' '<CRAWLER_PASSWORD_ALT>=CRAWLER_PASSWORD_ALT' \
    '<CRAWLER_PASSWORD>=CRAWLER_PASSWORD' '<CRAWLER_SECOND_SECRET>=CRAWLER_SECOND_SECRET'
$FILL "$CRAWLER/submit_scambusters.py" '<SCAMBUSTERS_FORM_ID>=SCAMBUSTERS_FORM_ID' \
    '<REPORTER_NAME>=SCAMBUSTERS_REPORTER' '<TEAM_NAME>=SCAMBUSTERS_TEAM'

say "Python packages"
/usr/bin/python3 -m pip install --user -q -r "$REPO/worker/requirements.txt" \
    -r "$REPO/worker/crawler/requirements.txt"
/usr/bin/python3 -m pip check || warn "pip check reported a conflict (on the live workers it reports only pygobject/pycairo, from Ubuntu's own packages)"
( cd "$SRC" && /usr/bin/python3 -c "
import pika, curl_cffi, html2text, pytesseract, whois, PIL, cachetools, bs4, iocsearcher, openai, selenium
import utils.keyword_utils, utils.screenshot
assert hasattr(whois, 'whois'), 'the whois module is not python-whois'
print('worker imports OK')" )
( cd "$CRAWLER" && /usr/bin/python3 -c "
import seleniumbase, sbvirtualdisplay, requests, hyip_classifier
print('crawler imports OK')" )
[ -x /home/ubuntu/.local/bin/iocsearcher ] || die "iocsearcher was not installed to /home/ubuntu/.local/bin"
tesseract --list-langs 2>&1 | grep -qx eng || die "Tesseract has no eng language data"

if [ $OLLAMA = 1 ]; then
    say "Ollama $OLLAMA_VERSION + $OLLAMA_MODEL"
    if ! ollama --version 2>/dev/null | grep -qF "$OLLAMA_VERSION"; then
        curl -fsSL https://ollama.com/install.sh | OLLAMA_VERSION=$OLLAMA_VERSION sh
    fi
    # Restart Ollama only when its drop-in changed: a restart unloads the model.
    OLLAMA_CHANGED=0
    cmp -s "$REPO/worker/systemd/ollama.service.d/90-prompt-cache.conf" \
        /etc/systemd/system/ollama.service.d/90-prompt-cache.conf || OLLAMA_CHANGED=1
    sudo install -D -m 0644 "$REPO/worker/systemd/ollama.service.d/90-prompt-cache.conf" \
        /etc/systemd/system/ollama.service.d/90-prompt-cache.conf
    sudo systemctl daemon-reload
    sudo systemctl enable ollama
    if [ $OLLAMA_CHANGED = 1 ]; then sudo systemctl restart ollama; else sudo systemctl start ollama; fi
    sleep 5
    # The pull draws a progress bar; keep only its last line so the install log stays readable.
    ollama pull "$OLLAMA_MODEL" 2>&1 | tr '\r' '\n' | sed -E 's/\x1b\[[0-9;?]*[A-Za-z]//g' | awk 'NF' | tail -n 1
    curl -fsS --max-time 120 http://localhost:11434/api/chat -d "{\"model\":\"$OLLAMA_MODEL\",\"messages\":[{\"role\":\"user\",\"content\":\"Reply with the word ready.\"}],\"stream\":false,\"logprobs\":true,\"top_logprobs\":5}" \
        | python3 -c "import sys, json; r = json.load(sys.stdin); assert r.get('logprobs'), 'no logprobs'; print('Ollama answered:', r['message']['content'].strip()[:40])"
fi

say "SSH key for sending results to the broker"
if [ ! -f /home/ubuntu/.ssh/id_ed25519 ]; then
    mkdir -p -m 700 /home/ubuntu/.ssh
    ssh-keygen -q -t ed25519 -N '' -C "crimson-worker-$(hostname)" -f /home/ubuntu/.ssh/id_ed25519
fi

say "systemd units"
sudo install -m 0644 "$REPO/worker/systemd/crimson-worker@.service" \
    "$REPO/worker/systemd/crimson-chromium-tmp-clean.service" \
    "$REPO/worker/systemd/crimson-chromium-tmp-clean.timer" \
    "$REPO/worker/systemd/crimson-crawler.service" \
    "$REPO/worker/systemd/crimson-crawler.timer" \
    "$REPO/worker/systemd/crimson-archive.service" \
    "$REPO/worker/systemd/crimson-archive.timer" /etc/systemd/system/
sudo install -m 0644 "$REPO/worker/systemd/tmpfiles.d/crimson-chromium.conf" /etc/tmpfiles.d/crimson-chromium.conf
if [ "$CRAWLER_TIME" = 03:00 ]; then
    sudo rm -f /etc/systemd/system/crimson-crawler.timer.d/schedule.conf
else
    # Same form as worker/systemd/crimson-crawler.timer.d/vm2-schedule.conf: the empty OnCalendar=
    # clears the base unit's 03:00 slot, otherwise systemd keeps both and runs two passes a day.
    sudo mkdir -p /etc/systemd/system/crimson-crawler.timer.d
    printf '# Installed by deploy/install-worker.sh --crawler-time %s\n[Timer]\nOnCalendar=\nOnCalendar=*-*-* %s:00\n' \
        "$CRAWLER_TIME" "$CRAWLER_TIME" | sudo tee /etc/systemd/system/crimson-crawler.timer.d/schedule.conf >/dev/null
fi
if [ "$PACKAGE_DAY" = 2 ]; then
    sudo rm -f /etc/systemd/system/crimson-archive.service.d/package-day.conf
else
    sudo mkdir -p /etc/systemd/system/crimson-archive.service.d
    printf '# Installed by deploy/install-worker.sh --package-day %s\n[Service]\nEnvironment=CRIMSON_ARCHIVE_PACKAGE_DAY=%s\n' \
        "$PACKAGE_DAY" "$PACKAGE_DAY" | sudo tee /etc/systemd/system/crimson-archive.service.d/package-day.conf >/dev/null
fi
sudo systemctl daemon-reload
sudo systemctl enable --now crimson-chromium-tmp-clean.timer
# Daily at 16:00-17:00 UTC; packages the month before from the --package-day of each month.
# Until the broker accepts this VM's key (step 1 below) its runs fail
# and delete nothing; the first run after that copies everything that is due.
sudo systemctl enable --now crimson-archive.timer
for i in $INSTANCES; do
    # restart, not just --now, so a re-run loads the files it just updated. A domain a worker
    # was holding goes back to the queue unacknowledged and another worker takes it.
    sudo systemctl enable "crimson-worker@$i.service"
    sudo systemctl restart "crimson-worker@$i.service"
done

say "Status"
sleep 10
systemctl --no-pager --plain list-units 'crimson*' ollama.service || true
for i in $INSTANCES; do
    sudo journalctl -u "crimson-worker@$i.service" -n 3 --no-pager || true
done

cat <<EOF

Worker installed from $(git -C "$REPO" rev-parse --short HEAD 2>/dev/null || echo "this checkout"), instances: $INSTANCES.
Next:
  1. Append this VM's public key to /home/ubuntu/.ssh/authorized_keys on the broker ($BROKER_IP);
     the broker accepts key logins only:
       $(cat /home/ubuntu/.ssh/id_ed25519.pub)
  2. Connect once and check the broker's host key fingerprint:
       ssh -i /home/ubuntu/.ssh/id_ed25519 ubuntu@$BROKER_IP true
  3. On the broker, cryptoscams should now show $(echo $INSTANCES | wc -w) more consumer(s).
  4. After commissioning the crawler (guide, Phase 6), start its daily $CRAWLER_TIME UTC pass:
       sudo systemctl enable --now crimson-crawler.timer
EOF
