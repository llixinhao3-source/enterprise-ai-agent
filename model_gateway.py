"""Local structured-generation adapters. Only explicit refusal permits failover."""

import json
import os
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

import route_guard

_media = ContextVar("media_context", default=None)
SCHEMA = (
    route_guard.SCHEMA
    + """
CREATE TABLE IF NOT EXISTS model_slots(id TEXT PRIMARY KEY,stage TEXT,expires REAL);
"""
)
LOCAL_PORT = int(os.getenv("OLLAMA_LOCAL_PORT", "11434"))
if not 1 <= LOCAL_PORT <= 65535:
    raise ValueError("OLLAMA_LOCAL_PORT 超出端口范围")
BASE = f"http://127.0.0.1:{LOCAL_PORT}"
PATHS = {"ollama": "/api/generate", "chat": "/v1/chat/completions"}


class ModelError(ValueError):
    pass


class ModelTimeout(ModelError):
    pass


class Busy(ValueError):
    pass


class LocalOnly(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


open_local = build_opener(ProxyHandler({}), LocalOnly()).open


def routes():
    try:
        data = json.loads(os.getenv("MODEL_ROUTES") or "{}")
        if not isinstance(data, dict):
            raise TypeError()
        for alias, items in data.items():
            if (
                not alias.strip()
                or not isinstance(items, list)
                or not 1 <= len(items) <= 2
            ):
                raise ValueError()
            for item in items:
                if (
                    not isinstance(item, dict)
                    or set(item) != {"protocol", "model"}
                    or item["protocol"] not in PATHS
                    or not isinstance(item["model"], str)
                    or not item["model"].strip()
                ):
                    raise ValueError()
            if len(items) == 2 and items[0] == items[1]:
                raise ValueError()
        return data
    except (TypeError, ValueError) as exc:
        raise ModelError("请检查 MODEL_ROUTES 模型配置") from exc


def limit():
    value = os.getenv("MODEL_CONCURRENCY", "4")
    if (
        not value.isascii()
        or not value.isdigit()
        or len(value) > 3
        or not 1 <= int(value) <= 128
    ):
        raise ModelError("MODEL_CONCURRENCY 应为 1 至 128")
    return int(value)


@contextmanager
def admission(database, stage):
    slot = uuid.uuid4().hex
    with database() as db, db:
        db.execute("BEGIN IMMEDIATE")
        now = time.time()
        db.execute("DELETE FROM model_slots WHERE expires<=?", (now,))
        if db.execute("SELECT count(*) FROM model_slots").fetchone()[0] >= limit():
            raise Busy("部门模型并发已满，请稍后再试")
        if (
            stage == "verifier"
            and os.getenv("AGENT_VERIFIER_MODE") == "selective"
            and db.execute(
                "SELECT 1 FROM model_slots WHERE stage='verifier' LIMIT 1"
            ).fetchone()
        ):
            raise Busy("独立核对正在处理其他申请")
        db.execute("INSERT INTO model_slots VALUES(?,?,?)", (slot, stage, now + 120))
    context = _media.set(
        (database, stage) if stage in ("media", "media_replay") else None
    )
    try:
        yield
    finally:
        _media.reset(context)
        with database() as db, db:
            db.execute("DELETE FROM model_slots WHERE id=?", (slot,))


def request(item, prompt, choices):
    schema = {
        "type": "object",
        "properties": {"decision": {"type": "string", "enum": choices}},
        "required": ["decision"],
        "additionalProperties": False,
    }
    body = {"model": item["model"], "stream": False}
    if item["protocol"] == "ollama":
        body.update(prompt=prompt, format=schema, options={"temperature": 0})
    else:
        body.update(
            messages=[{"role": "user", "content": prompt}],
            temperature=0,
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "decision", "strict": True, "schema": schema},
            },
        )
    return Request(
        BASE + PATHS[item["protocol"]],
        json.dumps(body).encode(),
        {"Content-Type": "application/json"},
    )


def decode(protocol, data, choices):
    if (
        data.get("error")
        or data.get("done") is False
        or data.get("done_reason") not in (None, "stop")
    ):
        raise ModelError("模型结果未完成")
    if protocol == "chat":
        if data["choices"][0].get("finish_reason") not in (None, "stop"):
            raise ModelError("模型结果未完成")
        msg = data["choices"][0]["message"]
        text = msg["content"]
        counts = data.get("usage") or {}
        tokens = counts.get("prompt_tokens"), counts.get("completion_tokens")
    else:
        text = data["response"]
        tokens = data.get("prompt_eval_count"), data.get("eval_count")
    parsed = json.loads(text)
    if (
        not isinstance(parsed, dict)
        or set(parsed) != {"decision"}
        or parsed["decision"] not in choices
    ):
        raise ModelError("模型未返回允许的决策")
    if any(n is not None and (type(n) is not int or n < 0) for n in tokens):
        raise ModelError("模型用量异常")
    return parsed["decision"], tokens


def generate(alias, prompt, choices, usage, opener=open_local):
    if scope := _media.get():
        import resource_center

        with resource_center.track(*scope, alias) as rows:
            decision = _generate(alias, prompt, choices, rows, opener)
            if usage is not None:
                usage.extend(rows)
            return decision
    return _generate(alias, prompt, choices, usage, opener)


def _generate(alias, prompt, choices, usage, opener):
    items = routes().get(alias, [{"protocol": "ollama", "model": alias}])
    refused = []
    deadline = time.monotonic() + route_guard.policy()["timeout_seconds"]
    for item in items:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ModelError("规划模型已超时")
        try:
            with opener(request(item, prompt, choices), timeout=remaining) as response:
                data = json.load(response)
                decision, (n_in, n_out) = decode(item["protocol"], data, choices)
                gap = data.get("decision_gap")
                if type(gap) not in (int, float) or not 0 <= gap < 1e9:
                    gap = None
        except TimeoutError as exc:
            raise ModelTimeout("模型响应超时") from exc
        except HTTPError as exc:
            exc.close()
            if exc.code not in (404, 429):
                raise ModelError("模型响应异常，停止切换") from exc
            refused.append({**item, "status": exc.code})
            continue
        except (
            HTTPException,
            URLError,
            OSError,
            KeyError,
            TypeError,
            IndexError,
            AttributeError,
            ValueError,
        ) as exc:
            raise ModelError("模型结果无法确认，停止切换") from exc
        if time.monotonic() > deadline:
            raise ModelTimeout("模型响应超过时限，停止切换")
        if usage is not None:
            usage.append(
                {
                    **({"decision_gap": gap} if gap is not None else {}),
                    "kind": "generation",
                    "model": item["model"],
                    "alias": alias,
                    "protocol": item["protocol"],
                    "refused": refused,
                    "input": n_in,
                    "output": n_out,
                    "calls": 1,
                }
            )
        return decision
    raise ModelError("模型路由不可用，请检查服务及限流状态")
