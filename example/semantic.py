"""用 BGE 写入三条原文，在另一个进程里提问。"""

import argparse
import json
from pathlib import Path
from time import perf_counter

from mem_lite import BgeSmallZh, Memory
from mem_lite.embeddings import REVISION

TEXTS = ("喝咖啡不加糖", "周末喜欢徒步", "通勤坐地铁")
QUESTIONS = (("拿铁要加糖吗？", 0), ("平时怎么去上班？", 2))


def run(stage, path, model_dir):
    encoder = BgeSmallZh(model_dir)
    scope = {"user_id": "u1"}
    with Memory(embed=encoder, path=path) as memory:
        if stage == "write":
            if memory.get_all(filters=scope)["results"]:
                raise ValueError("请使用新的演示目录")
            start = perf_counter()
            ids = [memory.add(text, **scope, run_id="r1", infer=False)["results"][0]["id"] for text in TEXTS]
            return {"ids": ids, "revision": REVISION, "write_seconds": perf_counter() - start}
        ids = {r["memory"]: r["id"] for r in memory.get_all(filters=scope)["results"]}
        answers = []
        for question, index in QUESTIONS:
            start = perf_counter()
            rows = memory.search(question, filters=scope, top_k=1)["results"]
            elapsed = perf_counter() - start
            first = rows[0] if rows else {}
            expected = ids[TEXTS[index]]
            answer = {
                "question": question,
                "expected": expected,
                "actual": first.get("id"),
                "memory": first.get("memory"),
                "score": first.get("score"),
                "seconds": elapsed,
            }
            if answer["actual"] != expected:
                answer["diagnostic"] = memory.search(question, filters=scope, threshold=0)["results"]
            answers.append(answer)
        return {"hits": sum(a["actual"] == a["expected"] for a in answers), "answers": answers, "revision": REVISION}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["write", "query"])
    parser.add_argument("path", type=Path)
    parser.add_argument("model_dir", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(**vars(args)), ensure_ascii=False))
