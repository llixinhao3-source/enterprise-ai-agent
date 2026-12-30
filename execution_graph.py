"""Synchronous LangGraph pauses. Checkpoint, vote and local effects share a transaction."""

from contextlib import closing, contextmanager
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

import workflows


class AtomicSaver(SqliteSaver):
    @contextmanager
    def cursor(self, transaction=True):
        # setup() runs before BEGIN on the first handoff. Never commit from a graph thread.
        with self.lock, closing(self.conn.cursor()) as cursor:
            if not self.conn.in_transaction:
                raise RuntimeError("Missing transaction")
            yield cursor


def prepare(db):
    SqliteSaver(db).setup()


class State(TypedDict, total=False):
    run: str
    phase: str
    attempt: int


def advance(db, p, event):
    job = p["job"]

    def plan(state):
        reply = interrupt("prepare")
        return {"phase": "approval" if reply == "prepared" else "rejected"}

    def review(state):
        reply = interrupt("approval")
        return {"phase": "execute" if reply == "approve" else "rejected"}

    def execute(state):
        seq = state["attempt"] + 1
        text = db.execute("SELECT body FROM jobs WHERE id=?", (job,)).fetchone()[0]
        history = workflows.history(db, job)
        if len(history["attempts"]) != seq - 1:
            raise ValueError("执行次数与断点不一致")
        workflows.execute(db, job, text, history["steps"], seq)
        status = db.execute("SELECT status FROM jobs WHERE id=?", (job,)).fetchone()[0]
        return {
            "phase": "retry"
            if status == "failed" and seq < workflows.LIMIT
            else status,
            "attempt": seq,
        }

    def retry(state):
        if interrupt("retry") != "retry":
            raise ValueError("重试指令不符")
        return {"phase": "execute"}

    graph = StateGraph(State)
    graph.add_node("prepare", plan)
    graph.add_node("approval", review)
    graph.add_node("execute", execute)
    graph.add_node("retry", retry)
    graph.add_edge(START, "prepare")
    for node in ("prepare", "approval", "execute"):
        graph.add_conditional_edges(
            node,
            lambda state: (
                state["phase"]
                if state["phase"] in {"approval", "execute", "retry"}
                else END
            ),
        )
    graph.add_edge("retry", "execute")
    app = graph.compile(checkpointer=AtomicSaver(db))
    config = {"configurable": {"thread_id": p["run"]}}
    if event == "start":
        arg = {"run": p["run"], "phase": "prepare", "attempt": 0}
    else:
        state = app.get_state(config)
        if (
            state.next != (p["phase"],)
            or state.values.get("run") != p["run"]
            or state.config["configurable"]["checkpoint_id"] != p["checkpoint"]
        ):
            raise ValueError("断点不一致，停止执行")
        if event not in {
            "prepare": {"prepared", "reject"},
            "approval": {"approve", "reject"},
            "retry": {"retry"},
        }.get(p["phase"], set()):
            raise ValueError("当前阶段不能执行该操作")
        arg = Command(resume=event)
    app.invoke(arg, config, durability="sync")
    state = app.get_state(config)
    phase = state.values["phase"]
    if phase == "rejected":
        db.execute("UPDATE jobs SET status='rejected' WHERE id=?", (job,))
    db.execute(
        "UPDATE packets SET phase=?,checkpoint=? WHERE job=?",
        (phase, state.config["configurable"]["checkpoint_id"], job),
    )
