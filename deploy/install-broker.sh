#!/bin/bash
# Set up the Crimson broker (Phases 1-2: RabbitMQ, the CertStream listener and the URL filters) on
# a fresh Ubuntu 22.04 VM. Run it as ubuntu from a clone of this repository:
#
#   git clone https://github.com/ja963mes/Crimson.git /home/ubuntu/crimson-repo
#   cp /home/ubuntu/crimson-repo/deploy/crimson.env.example /home/ubuntu/.crimson_env.systemd
#   chmod 600 /home/ubuntu/.crimson_env.systemd
#   nano /home/ubuntu/.crimson_env.systemd        # RABBITMQ_USER, RABBITMQ_PASS, CERTSTREAM_URL
#   bash /home/ubuntu/crimson-repo/deploy/install-broker.sh
#
# It lays the files out the way the live broker has them (/home/ubuntu/crimson/src), installs the
# pinned Python packages, RabbitMQ's config, account and queue policies, and the systemd units,
# then starts the filters, the listener and the daily job that packages this VM's own logs. It
# checks the archive disk (mounted at /home/ubuntu/storage) but does not set it up: that is a
# manual step, in the guide's "The archive". Re-running it updates the deployed copies; queues,
# logs and the archive are left alone.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
ENV_FILE=/home/ubuntu/.crimson_env.systemd
APP=/home/ubuntu/crimson
SRC=$APP/src
STORAGE=/home/ubuntu/storage
ARCHIVE=$STORAGE/crimson-archive

say() { printf '\n== %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
envget() { python3 "$REPO/deploy/envfile.py" get "$ENV_FILE" "$1"; }

[ "$(id -un)" = ubuntu ] || die "run this as the ubuntu user (the units run as ubuntu)"
[ -f "$ENV_FILE" ] || die "$ENV_FILE is missing; copy deploy/crimson.env.example there and fill it in"
chmod 600 "$ENV_FILE"
RABBITMQ_USER=$(envget RABBITMQ_USER)
RABBITMQ_PASS=$(envget RABBITMQ_PASS)
CERTSTREAM_URL=$(envget CERTSTREAM_URL)
[ -n "$RABBITMQ_USER" ] && [ -n "$RABBITMQ_PASS" ] || die "set RABBITMQ_USER and RABBITMQ_PASS in $ENV_FILE"
case "$CERTSTREAM_URL" in
    ws://*|wss://*) [[ "$CERTSTREAM_URL" != *CERTSTREAM-HOST* ]] || die "set CERTSTREAM_URL in $ENV_FILE" ;;
    *) die "set CERTSTREAM_URL (ws://host:port/) in $ENV_FILE" ;;
esac

say "System packages"
sudo apt-get update -q
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q \
    rabbitmq-server python3 python3-pip python3-tz rsync git zstd

say "Files -> $SRC"
mkdir -p "$SRC/utils"
install -m 0644 "$REPO"/broker/listen.py "$REPO"/broker/send.py "$REPO"/broker/test_pipeline.py \
    "$REPO"/broker/cron.py "$REPO"/broker/archive_broker.py "$REPO"/ops/funnel_report.py "$SRC/"
install -m 0644 "$REPO"/broker/utils/keyword_utils.py "$REPO"/broker/utils/merged_crypto_words.txt.gz \
    "$SRC/utils/"
# listen.py's built-in default; the unit and the settings file set CERTSTREAM_URL anyway.
python3 "$REPO/deploy/envfile.py" fill "$ENV_FILE" "$SRC/listen.py" 'ws://<CERTSTREAM_IP>:8080/=CERTSTREAM_URL'

say "Python packages"
/usr/bin/python3 -m pip install --user -q -r "$REPO/broker/requirements.txt"
( cd "$SRC" && /usr/bin/python3 -c "import pika, websocket, pytz, PIL, utils.keyword_utils as k
assert k.match_domain_name_with_keywords('globalcrypto.com') and not k.match_domain_name_with_keywords('x.sadbirds.aws.dev')
print('keyword filter OK')" )

say "Archive disk -> $ARCHIVE"
# Crimson's archive is the broker's second disk (200 GB on the live broker), mounted at $STORAGE
# by an fstab line with nofail, so a missing disk cannot stop the VM from booting, and with the
# bare mount-point folder made immutable (chattr +i), so a copy that arrives while the disk is
# missing fails instead of filling the system disk. Both are set up by hand (guide, "The
# archive"); this only checks the disk and links collected_results, the archive's older name.
if mountpoint -q "$STORAGE"; then
    mkdir -p "$ARCHIVE"
    if [ -L "$APP/collected_results" ]; then
        echo "collected_results -> $(readlink "$APP/collected_results")"
    elif [ ! -e "$APP/collected_results" ]; then
        ln -s "$ARCHIVE" "$APP/collected_results"
    elif [ -d "$APP/collected_results" ] && [ -z "$(ls -A "$APP/collected_results")" ]; then
        rmdir "$APP/collected_results" && ln -s "$ARCHIVE" "$APP/collected_results"
    else
        warn "$APP/collected_results is a folder with files in it: move them into $ARCHIVE and replace it with a link (guide, \"The archive\")"
    fi
else
    warn "$STORAGE is not a mounted disk: the workers' copies and the archive jobs fail until it is (guide, \"The archive\")"
fi

say "systemd journal cap (200 MB)"
sudo install -D -m 0644 "$REPO/broker/systemd/journald.conf.d/crimson-size.conf" \
    /etc/systemd/journald.conf.d/crimson-size.conf
sudo systemctl restart systemd-journald

say "RabbitMQ"
# Restart RabbitMQ only when its config or drop-in changed: a restart drops every client, so the
# filters, the listener and every worker reconnect (the workers' services restart once).
RMQ_CHANGED=0
cmp -s "$REPO/broker/rabbitmq/rabbitmq.conf" /etc/rabbitmq/rabbitmq.conf || RMQ_CHANGED=1
cmp -s "$REPO/broker/systemd/rabbitmq-server.service.d/crimson-start-timeout.conf" \
    /etc/systemd/system/rabbitmq-server.service.d/crimson-start-timeout.conf || RMQ_CHANGED=1
sudo install -m 0644 "$REPO/broker/rabbitmq/rabbitmq.conf" /etc/rabbitmq/rabbitmq.conf
sudo install -D -m 0644 "$REPO/broker/systemd/rabbitmq-server.service.d/crimson-start-timeout.conf" \
    /etc/systemd/system/rabbitmq-server.service.d/crimson-start-timeout.conf
sudo systemctl daemon-reload
sudo systemctl enable rabbitmq-server
if [ $RMQ_CHANGED = 1 ]; then
    sudo systemctl restart rabbitmq-server
else
    echo "RabbitMQ config unchanged; not restarting it"
    sudo systemctl start rabbitmq-server
fi
sudo rabbitmqctl await_startup --timeout 600 >/dev/null
if sudo rabbitmqctl list_users -q | awk '{print $1}' | grep -qxF "$RABBITMQ_USER"; then
    sudo rabbitmqctl change_password "$RABBITMQ_USER" "$RABBITMQ_PASS" >/dev/null
else
    sudo rabbitmqctl add_user "$RABBITMQ_USER" "$RABBITMQ_PASS" >/dev/null
fi
sudo rabbitmqctl set_permissions -p / "$RABBITMQ_USER" '.*' '.*' '.*' >/dev/null
# listen.py logs in as the default guest account, which RabbitMQ allows only over localhost.
sudo bash "$REPO/broker/rabbitmq/set-policies.sh"

say "Listener, health check and filters"
sudo install -m 0644 "$REPO/broker/systemd/crimson-filter@.service" \
    "$REPO/broker/systemd/crimson-listener-health.service" \
    "$REPO/broker/systemd/crimson-listener-health.timer" /etc/systemd/system/
sudo install -m 0644 "$REPO/broker/systemd/crimson-listener.service" /etc/systemd/system/
sudo python3 "$REPO/deploy/envfile.py" fill "$ENV_FILE" /etc/systemd/system/crimson-listener.service \
    'ws://<CERTSTREAM_IP>:8080/=CERTSTREAM_URL'
sudo install -m 0755 "$REPO/broker/crimson-listener-health.sh" /usr/local/bin/crimson-listener-health.sh
sudo systemctl daemon-reload
# Filters first, so the listener's frames are consumed from the start. restart (not just --now)
# so a re-run loads the files it just updated.
sudo systemctl enable crimson-filter@1.service crimson-filter@2.service \
    crimson-listener.service crimson-listener-health.timer
sudo systemctl restart crimson-filter@1.service crimson-filter@2.service
sudo systemctl restart crimson-listener.service
sudo systemctl start crimson-listener-health.timer

say "Archive: this VM's own logs"
# Daily at 18:30-19:00 UTC; from the 2nd of a month it packages the month before onto the archive
# disk and deletes it here. archive_broker.py also checks the workers' packages, over SSH.
sudo install -m 0644 "$REPO/broker/systemd/crimson-archive-broker-logs.service" \
    "$REPO/broker/systemd/crimson-archive-broker-logs.timer" /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now crimson-archive-broker-logs.timer

say "Status"
sleep 15
systemctl --no-pager --plain list-units 'crimson*' rabbitmq-server.service
sudo rabbitmqctl list_queues -q name messages_ready messages_unacknowledged consumers
tail -n 5 "$SRC/sender-logs/websocket_listener.log" 2>/dev/null || true

cat <<EOF

Broker installed from $(git -C "$REPO" rev-parse --short HEAD 2>/dev/null || echo "this checkout").
Next:
  - Each worker's install-worker.sh prints an SSH public key. Append each one to
    /home/ubuntu/.ssh/authorized_keys here, so workers can copy results to the archive ($ARCHIVE).
  - Let workers reach this VM on TCP 5672 (RabbitMQ) and TCP 22 (SSH).
  - Check the feed: the urls queue should hold two consumers and incubation_queue should grow.
EOF
