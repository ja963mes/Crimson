"""Skip the 12-hour incubation for a test: put domains straight on cryptoscams for the workers.

Run on the broker with the RabbitMQ settings loaded (see the guide, Phase 3 Step 5):

    python3 test_pipeline.py                     # move the 3 OLDEST names from incubation_queue
    python3 test_pipeline.py --count 10          # move the 10 oldest
    python3 test_pipeline.py --domain example.com --domain other.example
                                                 # send these names; incubation is left alone

On a fresh broker the oldest incubating names are usually sites that are not live yet, so the
default run mostly proves the queue path (the worker logs them as unreachable). To test the later
stages (screenshot, classifier, copying results to the broker), send a --domain you know is live
and passes the content filter.
"""
import argparse
import os

import pika

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument('--domain', action='append', default=[], help='a host name to send straight to the workers')
ap.add_argument('--count', type=int, default=3, help='how many incubating names to move (default 3)')
args = ap.parse_args()

creds = pika.PlainCredentials(os.environ['RABBITMQ_USER'], os.environ['RABBITMQ_PASS'])
conn = pika.BlockingConnection(pika.ConnectionParameters('localhost', credentials=creds))
ch = conn.channel()


def send(domain):
    ch.basic_publish(exchange='', routing_key='cryptoscams', body=domain,
                     properties=pika.BasicProperties(delivery_mode=2))
    print(f" [->] Sent {domain} to cryptoscams.")


if args.domain:
    for d in args.domain:
        send(d.strip().lower())
else:
    print(f"[*] Moving the {args.count} oldest names from incubation_queue...")
    moved = 0
    for _ in range(args.count):
        method, props, body = ch.basic_get(queue='incubation_queue', auto_ack=False)
        if not body:
            break
        send(body.decode('utf-8'))
        ch.basic_ack(delivery_tag=method.delivery_tag)   # it leaves incubation
        moved += 1
    if not moved:
        print("[!] incubation_queue is empty.")
conn.close()
