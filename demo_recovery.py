"""Temporary named members, local tools and no external side effects."""

import json
import os
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from api import app
from verify_intent import CHALLENGE
from verify_reliability import SPACES, isolated, require


def run():
    with isolated() as members, TestClient(app) as client:
        os.environ["AGENT_PLANNERS"] = '{"default":"local"}'

        def call(url, data=None, actor="sam", code=200):
            token = next(iter(members[SPACES[0]][actor].values()))
            r = client.request(
                "GET" if data is None else "POST",
                url,
                json=data,
                headers={"Authorization": "Bearer " + token},
            )
            require(
                r.status_code == code,
                f"{url} {r.status_code} expected {code}: {r.text[:150]}",
            )
            return r.json()

        rows = []
        for index, action, value in [
            (2, "confirm", ""),
            (4, "confirm", ""),
            (2, "edit", "尺码不合"),
            (4, "cancel", ""),
            (2, "cancel", ""),
            (4, "edit", "颜色不符"),
        ]:
            text = CHALLENGE[index][1]
            if index == 2:
                text += "另存售后笔记。"
            job = call(
                "/jobs",
                {
                    "scenario": "returns",
                    "text": text,
                    "auto_plan": True,
                    "thread": "return-demo",
                },
                code=201,
            )
            key = job["id"]
            url = f"/jobs/{key}"
            route = url + "/resolve-reason"
            require(
                job["status"] == "held"
                and job["context"]["question"]
                and not job["attempts"],
                "missing question",
            )
            require(
                [key, "returns", "answer"] in call("/inbox")["items"], "not in inbox"
            )
            body = {"action": action, "value": value}
            call(route, body, "other", 409)
            call(url + "/clarify", {"answer": "确认"}, code=409)
            call(route, {"action": "edit", "value": "直接退款"}, code=409)
            with ThreadPoolExecutor(2) as pool:
                result, duplicate = pool.map(
                    lambda _, route=route, body=body: call(route, body), range(2)
                )
            require(duplicate["id"] == result["id"], "duplicate child")
            call(
                route,
                {"action": "confirm" if action == "cancel" else "cancel"},
                code=409,
            )
            require(not call("/inbox")["items"], "still open")
            source = call(url)
            row = {
                "text": text,
                "question": job["context"]["question"],
                "resolution": source["context"]["resolution"],
                "source": key,
                "steps": [],
                "states": [job["status"]],
            }
            rows.append(row)
            require(source["text"] == text and not source["attempts"], "source changed")
            if action == "cancel":
                require(not source["children"], "created after cancel")
                continue
            require(
                source["children"] == [result["id"]]
                and result["context"]["parent"] == key
                and result["context"]["thread"] == "return-demo",
                "broken history",
            )
            require(
                result["status"] == "pending"
                and result["approval"]["required"] == 2
                and not result["attempts"],
                "premature",
            )
            require(
                result["text"]
                == (
                    text.replace("穿着不舒服" if index == 2 else "包装没封好", value)
                    if value
                    else text
                ),
                "text changed",
            )
            row["steps"] = [s[0] for s in result["steps"]]
            require(
                row["steps"] == (["ticket", "note"] if index == 2 else ["ticket"]),
                "missing steps",
            )
            row["states"].append(result["status"])
            for who in ["amy", "bob"]:
                voted = call(f"/jobs/{result['id']}/decision", {"approved": True}, who)
                row["states"].append(voted["status"])
                require(
                    (not voted["attempts"] and voted["status"] == "pending")
                    if who == "amy"
                    else (len(voted["attempts"]) == 1 and voted["status"] == "done"),
                    "execution",
                )
        return rows


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
