"""Single-host review service. Only the trusted API supplies paths and evidence."""

import atexit, json, os, queue, subprocess, sys, threading, time
from pathlib import Path


def ms(start):
    return round((time.monotonic() - start) * 1000)


def serve():
    import resource
    from functools import lru_cache

    for lab in ("enterprise-rag-eval", "jewelry-ai-retouch", "ai-video-studio"):
        sys.path.insert(0, str(Path(os.environ["PREVIEW_LABS"]) / lab))

    @lru_cache(maxsize=2)
    def model(key):
        path = os.environ[key]
        if key == "PREVIEW_NLI":
            import multilingual_nli

            return multilingual_nli.load(path)
        import caption_review

        return caption_review.load(path)

    def registration_job(folder):
        import registration

        return registration.check(folder / "ref.png", folder / "photo.png")

    for raw in sys.stdin:
        data = json.loads(raw)
        folder = Path(data["folder"])
        result = dict(errors=[], timings={})
        cpu = time.process_time()
        for name, fn in (
            ("nli", lambda: model("PREVIEW_NLI")(data["premise"], data["claim"])),
            ("registration", lambda: registration_job(folder)),
            (
                "captions",
                lambda: model("PREVIEW_CLIP")(folder / "video.mp4", data["lines"]),
            ),
        ):
            start = time.monotonic()
            try:
                result[name] = fn()
            except Exception:
                result["errors"].append(name)
            result["timings"][name] = ms(start)
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        result.update(
            cpu_ms=round((time.process_time() - cpu) * 1000),
            peak_mib=round(peak / (1048576 if sys.platform == "darwin" else 1024)),
        )
        print(json.dumps(result), flush=True)


class Service:
    def __init__(self):
        self.lock = threading.Lock()
        self.proc = None
        self.config = None

    def close(self):
        p, self.proc = self.proc, None
        if p is not None:
            if p.poll() is None:
                p.kill()
            p.wait()
            p.stdin.close()
            p.stdout.close()

    def _spawn(self):
        allowed = (
            "PATH",
            "HOME",
            "TMPDIR",
            "LANG",
            "PYTHONPATH",
            "PREVIEW_LABS",
            "PREVIEW_NLI",
            "PREVIEW_CLIP",
            "SYSTEMROOT",
        )
        env = {k: os.environ[k] for k in allowed if k in os.environ}
        env.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
        return subprocess.Popen(
            [
                os.environ.get("PREVIEW_REVIEW_PYTHON") or sys.executable,
                "-u",
                str(Path(__file__).resolve()),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            env=env,
        )

    def call(self, data, timeout=120):
        if not self.lock.acquire(False):
            return dict(state="busy")
        start = time.monotonic()
        try:
            cfg = tuple(
                os.getenv(k)
                for k in (
                    "PREVIEW_LABS",
                    "PREVIEW_REVIEW_PYTHON",
                    "PREVIEW_NLI",
                    "PREVIEW_CLIP",
                )
            )
            if not any(cfg[2:]):
                return dict(state="disabled")
            cold = (
                self.proc is None or self.proc.poll() is not None or self.config != cfg
            )
            if cold:
                self.close()
                self.proc = self._spawn()
                self.config = cfg
            proc = self.proc
            q = queue.Queue()

            def exchange():
                try:
                    proc.stdin.write(json.dumps(data) + "\n")
                    proc.stdin.flush()
                    q.put(json.loads(proc.stdout.readline()))
                except Exception:
                    q.put(None)

            thread = threading.Thread(target=exchange, daemon=True)
            thread.start()
            try:
                out = q.get(timeout=timeout)
            except queue.Empty:
                self.close()
                return dict(state="timeout", latency_ms=ms(start))
            if not isinstance(out, dict) or "errors" not in out:
                raise ValueError("worker failed")
            state = (
                "ready"
                if not out["errors"]
                else "partial"
                if len(out["errors"]) < 3
                else "unavailable"
            )
            return dict(out, state=state, cold=cold, latency_ms=ms(start))
        except (OSError, ValueError, TypeError):
            self.close()
            return dict(state="unavailable", latency_ms=ms(start))
        finally:
            self.lock.release()


if __name__ == "__main__":
    serve()
else:
    service = Service()
    atexit.register(service.close)
