"""Publish committed outbox rows to Kafka with at-least-once delivery."""

import json
import logging
import os
import signal
import time

from relay.commerce.ledger import CommerceLedger


def producer_config():
    servers = os.getenv("RELAY_KAFKA_BOOTSTRAP", "")
    if not servers:
        raise RuntimeError("Set RELAY_KAFKA_BOOTSTRAP")
    protocol = os.getenv("RELAY_KAFKA_SECURITY_PROTOCOL", "SASL_SSL")
    if protocol not in {"SSL", "SASL_SSL", "PLAINTEXT"}:
        raise RuntimeError("Use SSL, SASL_SSL or explicit local PLAINTEXT")
    if protocol == "PLAINTEXT" and os.getenv("RELAY_KAFKA_ALLOW_PLAINTEXT") != "1":
        raise RuntimeError("PLAINTEXT requires RELAY_KAFKA_ALLOW_PLAINTEXT=1")
    config = {
        "bootstrap.servers": servers,
        "security.protocol": protocol,
        "enable.idempotence": True,
        "acks": "all",
        "client.id": "relay-outbox",
        "message.timeout.ms": 15000,
    }
    if protocol == "SASL_SSL":
        username = os.getenv("RELAY_KAFKA_USERNAME", "")
        password = os.getenv("RELAY_KAFKA_PASSWORD", "")
        if not username or not password:
            raise RuntimeError("Set Kafka SASL credentials")
        config.update({
            "sasl.mechanism": os.getenv("RELAY_KAFKA_SASL_MECHANISM", "SCRAM-SHA-512"),
            "sasl.username": username,
            "sasl.password": password,
        })
    if ca := os.getenv("RELAY_KAFKA_CA_FILE"):
        config["ssl.ca.location"] = ca
    return config


def next_event(store):
    with store.tx(False) as db:
        return db.execute(
            "SELECT e.id,e.sale,e.kind,e.ts FROM outbox_events e "
            "LEFT JOIN outbox_published p ON p.id=e.id "
            "WHERE p.id IS NULL ORDER BY e.id LIMIT 1"
        ).fetchone()


def publish_one(store, producer, topic):
    row = next_event(store)
    if not row:
        return False
    offset, sale, kind, occurred_at = row
    event = {
        "schema": 1,
        "id": f"{store.store_id}:{offset}",
        "store": store.store_id,
        "sale": sale,
        "kind": kind,
        "occurred_at": occurred_at,
    }
    outcome = []
    producer.produce(
        topic,
        key=f"{store.store_id}:{sale}".encode(),
        value=json.dumps(event, separators=(",", ":")).encode(),
        on_delivery=lambda error, message: outcome.append(error),
    )
    if producer.flush(30) or outcome != [None]:
        raise RuntimeError("Kafka did not acknowledge the outbox event")
    # A crash before this commit can redeliver the event with the same ID.
    with store.tx() as db:
        db.execute(
            "INSERT INTO outbox_published(id,published_at) VALUES (?,?) "
            "ON CONFLICT(id) DO NOTHING",
            (offset, time.time()),
        )
    return True


def main():
    from confluent_kafka import Producer

    store = CommerceLedger()
    if not store.dsn:
        raise RuntimeError("Kafka publishing requires the durable PostgreSQL store")
    topic = os.getenv("RELAY_KAFKA_TOPIC", "relay.sales.v1")
    producer = Producer(producer_config())
    logging.basicConfig(level=logging.INFO)
    stopping = False

    def stop(signum, frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    while not stopping:
        try:
            if not publish_one(store, producer, topic):
                time.sleep(1)
        except Exception:
            logging.exception("Outbox delivery paused; retrying")
            time.sleep(5)


if __name__ == "__main__":
    main()
