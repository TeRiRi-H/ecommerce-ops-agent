"""一个调查对应一个 Pi 子进程，通过私有管道交换 JSON 行。"""
import asyncio
import json
import os
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from app.services.harness.gateway import Gateway, Halt

ENTRY = Path(__file__).resolve().parents[4] / "pi-runtime/src/loop.ts"
Record = dict[str, Any]


async def _send(process: asyncio.subprocess.Process, payload: Record) -> None:
    assert process.stdin is not None
    process.stdin.write((json.dumps(payload, ensure_ascii=False) + "\n").encode())
    await process.stdin.drain()


async def proposals(start: Record, gate: Gateway) -> AsyncIterator[Record]:
    # 不继承数据库凭据、第三方密钥或应用配置。
    env = {k: v for k, v in os.environ.items()
           if k.upper() in {"PATH", "SYSTEMROOT", "TEMP", "TMP", "WINDIR"}}
    process = await asyncio.create_subprocess_exec(
        "node", str(ENTRY), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, env=env,
    )
    try:
        assert process.stdout is not None
        await _send(process, {**start, "run_id": gate.run_id})
        while True:
            line = await asyncio.wait_for(process.stdout.readline(), timeout=55)
            if not line:
                raise Halt("Pi 运行时或模型服务不可用")
            packet = json.loads(line)
            if packet.get("run_id") != gate.run_id:
                raise Halt("Pi 运行标识不匹配")
            gate.check()
            kind = packet["kind"]
            if kind == "done":
                return
            if kind == "model":
                gate.model()
            else:
                yield packet
            if kind in ("model", "tool"):
                await _send(process, {"id": packet["id"], "run_id": gate.run_id,
                                      "observation": packet.get("observation")})
    finally:
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass  # 子进程已正常退出。
        await process.wait()
