"""Opt-in, metered acceptance run on a loopback live.py server. No production URL."""
import argparse
import json
import os
import statistics
import time
from pathlib import Path
from uuid import uuid4

import httpx

CASES = [
    (["marx", "keynes", "nietzsche"], "机器把产量翻倍了，应该涨工资还是把周五还给员工？",
     "我选放假。哪怕少领一成工资，我也想每周多陪女儿一天。"),
    (["turing", "newton", "von-neumann"], "隔着屏幕聊了半年都没识破对方是机器，这足以证明它懂我吗？",
     "它记得我的生日，还会在我难过时主动安慰我，这就叫懂我。"),
    (["confucius", "kant", "socrates"], "好友求我替他隐瞒一次考试作弊，我该答应吗？",
     "他说下次绝不再犯，我觉得给朋友一次机会比守规矩重要。"),
    (["plato", "aristotle", "hegel"], "如果一幅画无人欣赏，画家还算成功吗？",
     "我画画只为自己高兴，别人看不看根本不重要。"),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", type=int, choices=range(1, len(CASES) + 1))
    args = parser.parse_args()
    port = int(os.environ["PHASE2_LIVE_PORT"])
    url = f"http://127.0.0.1:{port}"
    speakers, times = set(), []
    with httpx.Client(base_url=url, timeout=35, trust_env=False) as client, args.output.open("x", encoding="utf8") as out:
        status = client.get("/health").raise_for_status().json()
        assert status["retrieval"] == "ready" and status["speakers"] == 12
        assert "真实对话" in client.get("/3d.html").raise_for_status().text
        print("# 柱廊圆桌 · 本机真实模型实测\n\n每桌五次发言。第四次由玩家点名首位发言人反驳，"
              "使用 GLM-5.3，其余使用 GLM-5.3-Flash。时间包含检索、生成和保存。", file=out)
        for i, (seats, topic, claim) in enumerate(CASES, 1):
            if args.case and args.case != i:
                continue
            token = client.post("/session", json={"player_id": str(uuid4())}).raise_for_status().json()["token"]

            def call(**data):
                r = client.post("/roundtable", headers={"Authorization": "Bearer " + token}, json=data)
                result = r.raise_for_status().json()
                if result.get("offline") is not False or result.get("notice") or result.get("pending"):
                    raise RuntimeError(result.get("reason", "Unexpected response"))
                return result["room"]

            print("\n## " + topic, file=out)
            assert call() is None
            steps = [dict(action="open", guests=seats, text=topic), dict(action="next"), dict(action="next"),
                     dict(action="speak", text=claim, target=seats[0], challenge=True), dict(action="next")]
            for index, (step, expected) in enumerate(zip(steps, seats + seats[:2], strict=True)):
                started = time.perf_counter()
                room = call(**step, revision=index)
                elapsed = time.perf_counter() - started
                times.append(elapsed)
                turn = room["lines"][-1]
                speakers.add(turn["speaker"])
                assert turn["speaker"] == expected and room["revision"] == index + 1
                assert turn["player"] == (claim if index == 3 else "")
                assert turn["challenge"] == (index == 3)
                assert len(set(t["line"] for t in room["lines"])) == index + 1
                assert not any(s in json.dumps(turn, ensure_ascii=False) for s in ["reasoning_content", "<think", "【对白"])
                if index == 3:
                    print("\n**我**　" + claim, file=out)
                print(f"\n**{expected}**　{elapsed:.2f} 秒　{turn['line']}\n\n> {turn['point']}", file=out, flush=True)
                print(i, index + 1, expected, f"{elapsed:.2f}s", flush=True)
            done = call(action="end", revision=len(steps))
            assert done["ended"] and done == call() and done["lines"] == room["lines"]
    print(len(speakers), "speakers", len(times), "responses, median", round(statistics.median(times), 2))


if __name__ == "__main__":
    main()
