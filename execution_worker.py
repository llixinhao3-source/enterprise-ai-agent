"""Trusted worker for a local department store. No API or reviewer key needed."""

import argparse
import logging
import re
import time

import delivery_queue
import governance
import service
import workspace


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("--space", default="")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch("[a-zA-Z0-9_-]{1,48}", args.name):
        parser.error("invalid worker name")
    workspace.scope.set(args.space)
    governance.identity.set((args.name, "worker"))
    with service.database() as db:
        while True:
            ticket = delivery_queue.claim(db, args.name)
            if ticket:
                try:
                    delivery_queue.beat(db, ticket)
                    print(ticket[0], delivery_queue.execute(db, ticket), flush=True)
                except delivery_queue.Stale:
                    logging.getLogger(__name__).warning(
                        "lease expired for job %s", ticket[0]
                    )
                except Exception:
                    logging.getLogger(__name__).exception(
                        "job %s interrupted", ticket[0]
                    )
                    if args.once:
                        raise
            if args.once:
                break
            if not ticket:
                time.sleep(1)


if __name__ == "__main__":
    main()
