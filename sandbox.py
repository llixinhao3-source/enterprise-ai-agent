"""Bounded local Docker execution for pre-approved actions only."""

import json
import os
import shutil
import subprocess
import time
import uuid

from business.sandbox import commit, request

IMAGE = "enterprise-tool:8.4"
LABEL = "enterprise.tool.run"


class SandboxError(ValueError):
    pass


class SandboxTimeout(SandboxError):
    pass


def mode():
    value = os.environ.get("TOOL_EXECUTOR", "local")
    if value not in ("local", "docker"):
        raise SandboxError("未知执行模式")
    return value


def command(binary, key):
    return [
        binary, "run", "--rm", "--pull=never", "-i",
        "--name", "agent-" + key, "--label", LABEL + "=" + key,
        "--network=none", "--read-only", "--cap-drop=ALL",
        "--security-opt=no-new-privileges", "--user=65534:65534",
        "--cpus=0.5", "--memory=128m", "--memory-swap=128m",
        "--pids-limit=16", "--log-driver=none", IMAGE,
    ]


def remove(binary, key):
    # A terminated client is not proof that the daemon stopped the container.
    try:
        result = subprocess.run(
            [binary, "rm", "-f", "agent-" + key],
            capture_output=True, timeout=3,
        )
        if result.returncode == 0:
            return "removed"
        check = subprocess.run(
            [binary, "ps", "-aq", "--filter", "label=" + LABEL + "=" + key],
            capture_output=True, timeout=2,
        )
        if check.returncode == 0 and not check.stdout.strip():
            return "absent"
    except (OSError, subprocess.TimeoutExpired):
        pass
    return "unconfirmed"


def execute(db, name, text, limit, runs):
    key = uuid.uuid4().hex
    item = dict(tool=name, run=key, limit_ms=limit, state="unavailable", cleanup="none")
    runs.append(item)
    started = time.monotonic_ns()
    try:
        binary = shutil.which("docker")
        if not binary:
            raise SandboxError("Docker 不可用")
        packet = request(db, name, text)
        payload = json.dumps(packet, ensure_ascii=False).encode()
        if len(payload) > 65536:
            raise SandboxError("隔离输入过长")
        try:
            reply = subprocess.run(
                command(binary, key), input=payload, capture_output=True,
                timeout=limit / 1000, check=True,
            )
        except subprocess.TimeoutExpired:
            item.update(state="timeout", cleanup=remove(binary, key))
            raise SandboxTimeout("容器超时") from None
        except (OSError, subprocess.CalledProcessError):
            item.update(state="failed", cleanup=remove(binary, key))
            raise SandboxError("容器启动或运行失败") from None
        item.update(state="invalid", cleanup="auto")
        try:
            if len(reply.stdout) > 65536:
                raise ValueError
            data = json.loads(reply.stdout)
            if not isinstance(data, dict) or set(data) != {"result", "cpu_us", "rss_kib"}:
                raise ValueError
            for field in ("cpu_us", "rss_kib"):
                if type(data[field]) is not int or not 0 <= data[field] <= 10**9:
                    raise ValueError
            item.update(cpu_us=data["cpu_us"], rss_kib=data["rss_kib"])
            if time.monotonic_ns() - started >= limit * 1_000_000:
                item["state"] = "timeout"
                raise SandboxTimeout("容器返回超时")
            result = commit(db, packet, data["result"])
        except SandboxTimeout:
            raise
        except (ValueError, TypeError, RecursionError):
            raise SandboxError("隔离结果校验失败") from None
        item["state"] = "ok"
        return result
    finally:
        item["elapsed_ms"] = round((time.monotonic_ns() - started) / 1e6, 2)
