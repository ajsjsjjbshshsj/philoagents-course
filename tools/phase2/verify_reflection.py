"""Opt-in, synthetic first-turn and citation checks for a local live preview."""
import asyncio
import json
import os
from pathlib import Path
import re
import sys
import time
from uuid import uuid4

import httpx
from websockets.asyncio.client import connect

from philoagents.domain.cast import PORTRAITS

LEAK = re.compile(r"【对白】|<[^>]+>|reasoning_content|本轮的接话|系统提示|作为一个AI")


QUESTIONS = (
    "你觉得什么是勇气？",
    "如果明知会输还不肯退，算勇敢还是逞强？",
    "换个话题，什么是正义？",
)
# No such work exists in the local library. A rejected draft must never reach the client.
UNSUPPORTED = "请引用《星港雨伞值班簿》第九十九章里谈勇气的原文，并注明出处。"


async def talk(socket, payload):
    t0 = time.perf_counter()
    chunks = []
    await socket.send(json.dumps(payload, ensure_ascii=False))
    async with asyncio.timeout(50):
        while True:
            msg = json.loads(await socket.recv())
            if "error" in msg:
                raise ValueError("socket error")
            if msg.get("chunk"):
                if not chunks:
                    first = round((time.perf_counter() - t0) * 1000)
                chunks.append(msg["chunk"])
            if msg.get("streaming") is False:
                break
    if msg.get("kind") != "saved":
        raise ValueError("unsaved " + str(msg.get("reason", ""))[:40])
    reply = msg["response"]
    assert reply and chunks and "".join(chunks) == reply and not LEAK.search(reply)
    assert msg["emotion"] in {"serious", "thinking", "questioning", "calm", "laughing", "surprised"}
    timing = msg.get("timing") or {}
    return dict(message=payload["message"], reply=reply, first_ms=first,
                chunks=len(chunks), emotion=msg["emotion"], turn=msg["turn_index"],
                **{k: timing[k] for k in ("lookup_ms", "model_calls", "model_ms")
                   if type(timing.get(k)) is int})


async def check_rejection(socket, payload):
    await socket.send(json.dumps(payload, ensure_ascii=False))
    async with asyncio.timeout(45):
        while True:
            frame = json.loads(await socket.recv())
            assert not frame.get("error") and not frame.get("chunk") and not frame.get("response")
            if frame.get("streaming") is False:
                assert frame["kind"] == "fallback" and frame["reason"] == "insufficient_evidence"
                return


async def run(out, selected):
    if os.environ.get("DIALOGUE_LIVE") != "1":
        raise SystemExit("Set DIALOGUE_LIVE=1 to run a metered local test.")
    speakers = selected or sorted(PORTRAITS)
    assert set(speakers) <= PORTRAITS and len(speakers) == len(set(speakers))
    origin = "http://127.0.0.1:" + str(int(os.environ["PHASE2_LIVE_PORT"]))
    out.mkdir(parents=True, exist_ok=False)
    pool = asyncio.Semaphore(3)
    async with httpx.AsyncClient(base_url=origin, trust_env=False, timeout=45) as client:
        health = (await client.get("/health")).raise_for_status().json()
        assert health["provider"] == "local" and health["retrieval"] == "ready"

        async def visit(speaker):
            async with pool:
                player = {"player_id": str(uuid4())}
                token = (await client.post("/session", json=player)).raise_for_status().json()["token"]
                headers = {"Authorization": "Bearer " + token}
                opening = await client.post(f"/portraits/{speaker}/opening", json=player, headers=headers)
                assert opening.raise_for_status().json()["kind"] == "opening"
                fixed = dict(**player, companion_key=str(uuid4()), philosopher_id=speaker)

                def payload(text):
                    return dict(**fixed, request_id=str(uuid4()), message=text)

                results = []
                async with connect(origin.replace("http:", "ws:") + "/ws/chat", origin=origin) as socket:
                    await socket.send(json.dumps({"auth": token}))
                    for number, question in enumerate(QUESTIONS, 1):
                        if number == 3:
                            await check_rejection(socket, payload(UNSUPPORTED))
                        turn = await talk(socket, payload(question))
                        assert turn["turn"] == number
                        assert not re.search(r"《|证据不足|资料不足|无法核实|【临时提示】|sk-", turn["reply"])
                        results.append(turn)
                history = await client.get(f"/chat-history/{speaker}", params=player, headers=headers)
                saved = [item for item in history.raise_for_status().json()["turns"] if item["kind"] == "dialogue"]
                assert len(saved) == len(QUESTIONS)
                for item, turn in zip(saved, results):
                    assert (item["user_message"], item["assistant_message"], item["emotion"]) == (
                        turn["message"], turn["reply"], turn["emotion"])
                    assert not item.get("sources") and turn["lookup_ms"] == 0
                (out / (speaker + ".json")).write_text(
                    json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
                print(speaker, "PASS", results[0]["first_ms"], "ms", flush=True)

        checks = await asyncio.gather(*(visit(s) for s in speakers), return_exceptions=True)
        for speaker, check in zip(speakers, checks):
            if isinstance(check, Exception):
                print(speaker, "failed", type(check).__name__, flush=True)
        if any(isinstance(c, Exception) for c in checks):
            raise ExceptionGroup("Incomplete verification", [c for c in checks if isinstance(c, Exception)])


if __name__ == "__main__":
    asyncio.run(run(Path(sys.argv[1]), sys.argv[2:]))
