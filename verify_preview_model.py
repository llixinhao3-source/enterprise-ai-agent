"""Local classification probe. Scores allowed labels with a real causal LM."""

import json, os, sys, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import torch
from transformers import AutoTokenizer, AutoModelForCausalLM, AutoModel


def main(folder, serve=False, encoder=False, second=None):
    torch.set_num_threads(4)
    tokenizer = AutoTokenizer.from_pretrained(folder, local_files_only=True)
    architecture = AutoModel if encoder else AutoModelForCausalLM
    model = architecture.from_pretrained(
        folder, local_files_only=True, use_safetensors=True
    ).eval()

    primary = (tokenizer, model, encoder)
    alternate = (
        (
            AutoTokenizer.from_pretrained(second, local_files_only=True),
            AutoModel.from_pretrained(
                second, local_files_only=True, use_safetensors=True
            ).eval(),
            True,
        )
        if second
        else None
    )

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            tokenizer, model, encoder = (
                alternate
                if alternate and body["model"] == "bge-small-zh-v1.5"
                else primary
            )
            if body["model"] == "simulate-busy":
                self.send_error(429)
                return
            allowed = body["format"]["properties"]["decision"]["enum"]
            if allowed == ["ready"]:
                data = {"templates": {"ready": "可用"}, "request": body["prompt"]}
            else:
                data = json.loads(body["prompt"])
            descriptions = [
                data["templates"].get(key, "用途不明确，未提及具体任务或受众")
                for key in allowed
            ]
            question = data["request"]
            rank = []
            count = 0
            subject = data.get("topic", "") + "短片" if serve else "咖啡短片"
            if encoder:
                texts = ["为这个句子生成表示以用于检索相关文章：" + question] + [
                    subject + "：" + d for d in descriptions
                ]
                tokens = tokenizer(
                    texts,
                    padding=True,
                    truncation=True,
                    max_length=512,
                    return_tensors="pt",
                )
                count = int(tokens["attention_mask"].sum())
                with torch.inference_mode():
                    vectors = torch.nn.functional.normalize(
                        model(**tokens).last_hidden_state[:, 0], dim=1
                    )
                    rank = (vectors[1:] @ vectors[0]).tolist()
            for desc in [] if encoder else descriptions:
                prefix = tokenizer.encode(
                    f"用户想制作{subject}。需求类别：{desc}。用户的具体描述：",
                    add_special_tokens=False,
                )
                answer = tokenizer.encode(question, add_special_tokens=False)
                count += len(prefix) + len(answer)
                with torch.inference_mode():
                    scores = (
                        model(torch.tensor([prefix + answer]))
                        .logits[0, len(prefix) - 1 : -1]
                        .log_softmax(-1)
                    )
                    rank.append(float(scores[range(len(answer)), answer].sum()))
            print(rank, file=sys.stderr)
            best = rank.index(max(rank))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(
                json.dumps(
                    dict(
                        response=json.dumps(dict(decision=allowed[best])),
                        decision_gap=sorted(rank)[-1] - sorted(rank)[-2]
                        if len(rank) > 1
                        else None,
                        prompt_eval_count=count,
                        eval_count=0,
                    )
                ).encode()
            )

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        if serve:
            print(server.server_port, flush=True)
            server.serve_forever()
            return
        os.environ.update(
            OLLAMA_LOCAL_PORT=str(server.server_port),
            PREVIEW_MODEL="planner",
            INFERENCE_TIMEOUT_SECONDS="60",
            MODEL_ROUTES=json.dumps(
                {
                    "planner": [
                        dict(protocol="ollama", model=x)
                        for x in ["simulate-busy", "Qwen2.5-0.5B-Instruct"]
                    ]
                }
            ),
        )
        import preview_planner

        policy = json.loads(Path("business/preview_project.json").read_text())
        policy["exclude"] = "(?!)"
        policy.pop("bare_request", None)  # measure the classifier before guardrails
        threading.Thread(target=server.serve_forever, daemon=True).start()
        report = []
        from fastapi import HTTPException
        from unittest.mock import patch

        original = preview_planner.model_gateway.generate
        for text, gold in [
            ("做条咖啡视频，给刚入职的店员讲操作步骤", "training"),
            ("咖啡视频给顾客介绍这季刚推出的饮品", "launch"),
            ("咖啡视频给门店伙伴讲解怎么准备器具", "training"),
            ("帮我做个咖啡短片", "clarify"),
            ("做个咖啡视频给吧台同事讲打烊前如何清洁", "training"),
            ("咖啡短片想让第一次到店的客人认识这款限定饮料", "launch"),
            ("咖啡短片主题还没决定", "clarify"),
            ("拍一条咖啡视频讲解门店的接单规范", "training"),
            ("咖啡视频想吸引路人来尝尝本月新口味", "launch"),
            ("给我一个咖啡视频，风格清新", "clarify"),
            ("咖啡视频，怎样让学徒掌握正确的出杯顺序", "training"),
            ("咖啡短片用于向老顾客推荐本周首发的特调", "launch"),
        ]:
            observed = []

            def capture(*args):
                value = original(*args)
                observed.append((value, args[3]))
                return value

            with patch.object(preview_planner.model_gateway, "generate", capture):
                try:
                    preview_planner.select(policy, text)
                except HTTPException as ex:
                    if ex.status_code != 422:
                        raise
            choice, usage = observed[0]
            report.append(dict(request=text, gold=gold, decision=choice, usage=usage))
        server.shutdown()
        print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main(
        sys.argv[1],
        "--serve" in sys.argv,
        "--encoder" in sys.argv,
        sys.argv[sys.argv.index("--bge") + 1] if "--bge" in sys.argv else None,
    )
