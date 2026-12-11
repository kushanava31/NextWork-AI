"""Measure a disposable loopback staging stack with synthetic accounts and postings."""

import argparse
import asyncio
import json
import math
import os
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from time import perf_counter
from urllib.parse import urlsplit
from uuid import UUID

import httpx


def quantile(values: list[float], fraction: float) -> float:
    return round(sorted(values)[math.ceil(len(values) * fraction) - 1], 2)


async def sign_in(client: httpx.AsyncClient, token: str) -> httpx.Response:
    return await client.post("/api/session", json={"token": token})


async def exercise(origin, token, opportunity, pdf, levels, requests):
    results = {}
    prefix = "/api/backend"
    headers = {"Origin": origin}
    paths = {
        "search": "/opportunities?q=Synthetic+Backend&limit=10",
        "details": f"/opportunities/{opportunity}",
        "profile": "/profile",
        "recommendations": "/recommendations?method=keyword",
    }
    async with httpx.AsyncClient(
        base_url=origin, headers=headers, timeout=35, trust_env=False
    ) as client:
        (await sign_in(client, token)).raise_for_status()
        for level in levels:
            gate = asyncio.Semaphore(level)
            samples = defaultdict(list)
            statuses = defaultdict(Counter)

            async def request(name, method, path, **body):
                async with gate:
                    before = perf_counter()
                    try:
                        response = await client.request(method, path, **body)
                        status = response.status_code
                    except httpx.HTTPError:
                        response, status = None, 0
                    elapsed = (perf_counter() - before) * 1000
                    samples[name].append(elapsed)
                    statuses[name][status] += 1
                    return response

            started = perf_counter()
            await asyncio.gather(
                *(
                    request(name, "GET", prefix + path)
                    for _ in range(requests)
                    for name, path in paths.items()
                )
            )
            read_elapsed = perf_counter() - started
            # Two simultaneous drafts should converge to the same record.
            drafts = await asyncio.gather(
                *(
                    request(
                        "draft",
                        "POST",
                        prefix + "/applications",
                        data={"opportunity_id": str(opportunity)},
                    )
                    for _ in range(2)
                )
            )
            ids = [
                item.json().get("id")
                for item in drafts
                if item is not None and item.is_success
            ]
            await request(
                "resume",
                "POST",
                prefix + "/documents",
                files={"file": ("synthetic.pdf", pdf, "application/pdf")},
            )
            turn = await request(
                "agent",
                "POST",
                prefix + "/agent/runs",
                json={"goal": "Find backend internships in Pune", "mode": "local"},
            )
            terminal = False
            if turn is not None and turn.is_success:
                stream = await request(
                    "sse",
                    "GET",
                    f"{prefix}/agent/runs/{turn.json()['run_id']}/events",
                    headers={"Accept": "text/event-stream"},
                )
                terminal = stream is not None and "event: run_finished" in stream.text
            await request("sign_in", "POST", "/api/session", json={"token": token})
            results[level] = {
                "read_rps": round(requests * len(paths) / read_elapsed, 2),
                "drafts_share_id": len(ids) == 2 and bool(ids[0]) and ids[0] == ids[1],
                "sse_terminal": terminal,
                "endpoints": {
                    name: {
                        "count": len(values),
                        "median_ms": round(median(values), 2),
                        "p95_ms": quantile(values, 0.95),
                        "p99_ms": quantile(values, 0.99),
                        "statuses": dict(statuses[name]),
                        "error_rate": round(
                            sum(
                                n
                                for code, n in statuses[name].items()
                                if not 200 <= code < 300
                            )
                            / len(values),
                            4,
                        ),
                    }
                    for name, values in samples.items()
                },
            }
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:3130")
    parser.add_argument("--opportunity", type=UUID, required=True)
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument(
        "--requests", type=int, default=8, help="Reads per endpoint per level"
    )
    args = parser.parse_args()
    url = urlsplit(args.url)
    if (
        url.scheme != "http"
        or url.hostname != "127.0.0.1"
        or url.path
        or url.fragment
        or url.query
        or url.username
    ):
        parser.error("Use a disposable IPv4 loopback HTTP staging origin.")
    if not 1 <= args.requests <= 25:
        parser.error("Choose 1 through 25 reads per endpoint per level.")
    print(
        json.dumps(
            asyncio.run(
                exercise(
                    args.url,
                    os.environ["NEXTMOVE_PHASE19_LOAD_TOKEN"],
                    args.opportunity,
                    args.pdf.read_bytes(),
                    (1, 4, 8),
                    args.requests,
                )
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
