"""One worker per department. Never re-post a graph with an unknown disposition."""

import argparse
import os
import subprocess
import tempfile
import time
from pathlib import Path

import httpx

import governance
import media_acceptance
import production
import service
import workspace

LIMIT = 8 * 1024 * 1024


def render(raw, template, caption):
    with tempfile.TemporaryDirectory() as folder:
        src = Path(folder) / "source.png"
        dst = Path(folder) / "result.webm"
        src.write_bytes(raw)
        subprocess.run(
            [
                "node",
                str(Path(__file__).with_name("studio_render.cjs")),
                str(src),
                str(dst),
                str(template),
            ],
            input=caption.encode(),
            check=True,
            timeout=50,
        )
        if dst.stat().st_size > LIMIT:
            raise ValueError("oversize")
        result = dst.read_bytes()
        if not result.startswith(b"\x1aE\xdf\xa3"):
            raise ValueError("invalid webm")
        return result


def comfy(db, key, engine, raw, prompt):
    port = int(os.environ["COMFY_PORT"])
    with httpx.Client(
        base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=8
    ) as client:
        if not prompt:
            name = key + ".png"
            uploaded = (
                client.post("/upload/image", files={"image": (name, raw, "image/png")})
                .raise_for_status()
                .json()
            )
            if uploaded["name"] != name:
                raise ValueError("unexpected filename")
            graph = {
                "1": {"class_type": "LoadImage", "inputs": {"image": name}},
                "2": {"class_type": engine, "inputs": {"image": ["1", 0]}},
                "3": {
                    "class_type": "SaveImage",
                    "inputs": {"images": ["2", 0], "filename_prefix": key},
                },
            }
            with db:
                db.execute("UPDATE productions SET state='sending' WHERE id=?", (key,))
            prompt = (
                client.post("/prompt", json={"prompt": graph})
                .raise_for_status()
                .json()["prompt_id"]
            )
            with db:
                db.execute(
                    "UPDATE productions SET prompt=?,state='processing' WHERE id=?",
                    (prompt, key),
                )
        for _ in range(40):
            history = client.get("/history/" + prompt).raise_for_status().json()
            if prompt in history:
                entry = history[prompt]
                if entry["status"]["status_str"] != "success":
                    raise ValueError("comfy failed")
                image = entry["outputs"]["3"]["images"][0]
                result = client.get("/view", params=image).raise_for_status().content
                if not result.startswith(b"\x89PNG\r\n\x1a\n") or len(result) > LIMIT:
                    raise ValueError("invalid png")
                return result
            time.sleep(0.5)
        raise TimeoutError()


def claim(db):
    with db:
        db.execute("BEGIN IMMEDIATE")
        now = time.time()
        stale = db.execute(
            "UPDATE productions SET state='uncertain',source=NULL WHERE state IN ('processing','sending') AND updated<? RETURNING id",
            (now - 600,),
        ).fetchall()
        for (expired,) in stale:
            production.propagate(db, expired, "uncertain")
        row = db.execute(
            """SELECT p.id,p.job,p.goal,p.engine,p.template,p.caption,p.source,p.prompt,p.attempt,plans.scenario,p.price
         FROM productions p JOIN plans ON plans.job=p.job WHERE p.state='queued' AND p.updated<=? ORDER BY p.updated LIMIT 1""",
            (now,),
        ).fetchone()
        if not row:
            return None
        (
            key,
            job,
            goal,
            engine,
            template,
            caption,
            raw,
            prompt,
            attempt,
            scene,
            price,
        ) = row
        rule = production.options(scene).get(goal)
        if not rule or (engine, template, price) != (
            rule["engine"],
            rule.get("templates", {}).get(scene),
            rule["estimate_fen"],
        ):
            db.execute(
                "UPDATE productions SET state='failed',source=NULL WHERE id=?", (key,)
            )
            production.propagate(db, key, "failed")
            governance.log(db, "production_disabled", job, production=key)
            return None
        db.execute(
            "UPDATE productions SET state='processing',attempt=attempt+1,updated=? WHERE id=?",
            (now, key),
        )
        governance.log(
            db, "production_started", job, production=key, attempt=attempt + 1
        )
        return key, job, engine, template, caption, raw, prompt, attempt + 1


def once(db):
    task = claim(db)
    if not task:
        return False
    key, job, engine, template, caption, raw, prompt, attempt = task
    result = None
    try:
        if engine == "studio":
            result = render(raw, template, caption)
        elif engine in ("PortfolioColorAdapter", "PortfolioResidualDiffusion"):
            result = comfy(db, key, engine, raw, prompt)
        else:
            raise ValueError("unknown engine")
        reason = media_acceptance.inspect(result, engine == "studio")
        if reason:
            state = "rework"
            result = None
        else:
            state = "done"
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        httpx.HTTPError,
        subprocess.SubprocessError,
    ) as exc:
        previous, remote = db.execute(
            "SELECT state,prompt FROM productions WHERE id=?", (key,)
        ).fetchone()
        if previous == "sending":
            state = "uncertain"
        elif isinstance(
            exc,
            (httpx.TransportError, TimeoutError, OSError, subprocess.SubprocessError),
        ):
            state = "queued" if attempt < 3 else ("uncertain" if remote else "failed")
        else:
            state = "failed"
    with db:
        updated = db.execute(
            """UPDATE productions SET state=?,artifact=?,completed=?,source=CASE WHEN ?='queued' THEN source END,updated=?
        WHERE id=? AND state IN ('processing','sending')""",
            (
                state,
                result,
                int(state == "done"),
                state,
                time.time() + (attempt * 2 if state == "queued" else 0),
                key,
            ),
        )
        if not updated.rowcount:
            return False
        if state in ("done", "rework"):
            db.execute("INSERT INTO media_checks VALUES(?,?)", (key, reason))
        if state == "rework":
            production.release.flag(db, job, key, "quality")
        production.propagate(db, key, state, result)
        governance.log(db, "production_" + state, job, production=key, attempt=attempt)
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--space", default="")
    args = parser.parse_args()
    workspace.scope.set(args.space)
    governance.identity.set(("", "production_worker"))
    with service.database() as db:
        while True:
            if not once(db):
                time.sleep(1)
