"""Bounded, process-local scheduler. Callers never supply a priority number."""

import atexit, os, threading, time
from project_inference import Service, service, ms


class Pool:
    def __init__(self, workers, capacity, wait):
        if not (1 <= len(workers) <= 4 and 0 <= capacity <= 32 and 0 < wait <= 120):
            raise ValueError("Invalid review capacity")
        self.workers = workers
        self.capacity = capacity
        self.wait = wait
        self.cv = threading.Condition()
        self.active = set()
        self.pending = []
        self.streak = 0

    def snapshot(self):
        with self.cv:
            return dict(
                workers=len(self.workers),
                active=len(self.active),
                queued=len(self.pending),
                capacity=self.capacity,
                wait_seconds=self.wait,
            )

    def next_ticket(self):
        prefer_repeat = self.streak >= 3
        return next((t for t in self.pending if t[1] == prefer_repeat), self.pending[0])

    def call(self, data):
        start = time.monotonic()
        repeat = data.get("repeat", False)
        ticket = (object(), repeat)
        with self.cv:
            if len(self.pending) + len(self.active) >= self.capacity + len(
                self.workers
            ):
                return dict(state="busy", queue_ms=0)
            self.pending.append(ticket)
            try:
                while True:
                    left = self.wait - (time.monotonic() - start)
                    if left <= 0:
                        return dict(state="queue_timeout", queue_ms=ms(start))
                    if (
                        len(self.active) < len(self.workers)
                        and self.next_ticket() is ticket
                    ):
                        slot = next(
                            i for i in range(len(self.workers)) if i not in self.active
                        )
                        self.active.add(slot)
                        self.streak = (
                            0
                            if repeat or not any(t[1] for t in self.pending)
                            else self.streak + 1
                        )
                        break
                    self.cv.wait(left)
            finally:
                self.pending.remove(ticket)
                self.cv.notify_all()
        try:
            delay = ms(start)
            return dict(
                self.workers[slot].call(data),
                queue_ms=delay,
                priority="repeat" if repeat else "first",
                worker=slot + 1,
            )
        finally:
            with self.cv:
                self.active.remove(slot)
                self.cv.notify_all()

    def close(self):
        for worker in self.workers:
            worker.close()


def configured():
    count = int(os.getenv("PREVIEW_REVIEW_WORKERS", "1"))
    if count not in range(1, 5):
        raise ValueError("Expected 1–4 review workers")
    return Pool(
        [service] + [Service() for _ in range(count - 1)],
        int(os.getenv("PREVIEW_REVIEW_QUEUE", "4")),
        float(os.getenv("PREVIEW_REVIEW_WAIT", "60")),
    )


pool = configured()
atexit.register(pool.close)
