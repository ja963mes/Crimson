#!/bin/bash
# Broker (VM4): the queue policies the live broker runs. They are server-side settings, so run this
# once on a new broker (sudo bash set-policies.sh). Policies may be set before the queues exist and
# apply when listen.py / send.py / recv.py declare them. Re-running it updates them in place.
#
#   urls             capped at 1 GiB; when full the oldest certificate frames are dropped
#   cryptoscams      capped at 1,000,000 hostnames; when full the oldest are dropped
#   incubation_queue no cap (send.py sets its 12-hour TTL and dead-letter route to cryptoscams)
#
# All three are lazy: messages are kept on disk rather than in memory.
set -euo pipefail

rabbitmqctl set_policy -p / --priority 1 --apply-to queues \
  cap-urls '^urls$' \
  '{"max-length-bytes":1073741824,"overflow":"drop-head","queue-mode":"lazy"}'

rabbitmqctl set_policy -p / --priority 1 --apply-to queues \
  cap-cryptoscams '^cryptoscams$' \
  '{"max-length":1000000,"overflow":"drop-head","queue-mode":"lazy"}'

rabbitmqctl set_policy -p / --priority 1 --apply-to queues \
  lazy-incubation '^incubation_queue$' \
  '{"queue-mode":"lazy"}'

rabbitmqctl list_policies -p /
