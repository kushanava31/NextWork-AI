"""Capture visual-review screenshots with an operator-issued disposable account.

Run against the local fixture frontend, with the token kept in an environment
variable. The token and account routes are never written to the gallery.
"""

import asyncio
import html
import json
import os
import re
from pathlib import Path

from playwright.async_api import async_playwright

PUBLIC = [
    "/",
    "/features",
    "/how-it-works",
    "/opportunities",
    "/for-students",
    "/pricing",
    "/about",
    "/contact",
    "/help",
    "/changelog",
    "/privacy",
    "/terms",
    "/login",
    "/signup",
]
PRIVATE = [
    "/app/dashboard",
    "/app/discover",
    "/app/discover/internships",
    "/app/discover/jobs",
    "/app/discover/hackathons",
    "/app/discover/research",
    "/app/saved",
    "/app/applications",
    "/app/career/profile",
    "/app/career/skills",
    "/app/career/projects",
    "/app/career/skill-gaps",
    "/app/career/market-intelligence",
    "/app/learning",
    "/app/interviews",
    "/app/agent",
    "/app/notifications",
    "/app/integrations",
    "/app/settings/account",
    "/app/settings/preferences",
    "/app/settings/privacy",
    "/app/settings/permissions",
    *[
        f"/onboarding/{step}"
        for step in (
            "profile",
            "resume",
            "career-goals",
            "preferences",
            "projects",
            "integrations",
            "review",
        )
    ],
]
SIZES = {"desktop": (1440, 900), "tablet": (768, 1024), "mobile": (390, 844)}


async def main():
    origin = os.getenv("NEXTMOVE_TEST_WEB_URL", "http://127.0.0.1:3001")
    token = os.environ["NEXTMOVE_TEST_TOKEN"]
    output = Path(os.environ["NEXTMOVE_REVIEW_DIR"])
    output.mkdir(exist_ok=True, parents=True)
    result = []
    async with async_playwright() as tools:
        browser = await tools.chromium.launch()

        async def review_device(device, width, height):
            context = await browser.new_context(
                viewport={"width": width, "height": height}
            )
            page = await context.new_page()

            async def capture(label, path):
                response = await page.goto(origin + path, wait_until="networkidle")
                heading = page.locator("main h1").first
                await heading.wait_for()
                scroll = await page.evaluate("document.documentElement.scrollWidth")
                filename = f"{device}-{label}.jpg"
                await page.screenshot(
                    path=output / filename,
                    full_page=True,
                    quality=82,
                    animations="disabled",
                )
                result.append(
                    dict(
                        device=device,
                        page=label,
                        file=filename,
                        status=response.status,
                        viewport=width,
                        scroll_width=scroll,
                        heading=await heading.inner_text(),
                        visible_errors=await page.get_by_text(
                            "Could not load this information", exact=True
                        ).all_text_contents(),
                    )
                )

            for path in PUBLIC:
                await capture(path.strip("/") or "home", path)
            await page.goto(origin + "/login")
            await page.get_by_label("Access token").fill(token)
            await page.get_by_role("button", name="Sign in", exact=True).click()
            await page.wait_for_url("**/app/dashboard")
            for path in PRIVATE:
                label = re.sub(r"[^a-z0-9/-]+", "-", path.strip("/")).replace("/", "-")
                query = (
                    "?role=Software%20Engineer"
                    if path.endswith(("skill-gaps", "market-intelligence", "learning"))
                    else ""
                )
                await capture(label, path + query)
            detail = await page.request.get(
                origin + "/api/backend/opportunities?limit=1"
            )
            listings = (await detail.json()).get("items", [])
            if listings:
                await capture(
                    "opportunity-detail", "/app/discover/" + listings[0]["id"]
                )
            for resource, label, route, field in (
                ("applications", "application-detail", "/app/applications/", "id"),
                ("agent/runs", "agent-conversation", "/app/agent/", "run_id"),
            ):
                response = await page.request.get(
                    origin + "/api/backend/" + resource + "?limit=1"
                )
                items = (await response.json()).get("items", [])
                if items:
                    await capture(label, route + items[0][field])
            await context.close()

        await asyncio.gather(
            *(
                review_device(device, width, height)
                for device, (width, height) in SIZES.items()
            )
        )
        await browser.close()
    result.sort(key=lambda row: (list(SIZES).index(row["device"]), row["page"]))
    (output / "review-report.json").write_text(json.dumps(result, indent=2))
    sections = []
    for device in SIZES:
        cards = "".join(
            f'<figure><a href="{row["file"]}"><img src="{row["file"]}" loading="lazy" alt="{html.escape(row["heading"])}"></a>'
            f"<figcaption>{html.escape(row['page'])}</figcaption></figure>"
            for row in result
            if row["device"] == device
        )
        sections.append(
            f'<section id="{device}"><h2>{device.title()}</h2><div class="gallery">{cards}</div></section>'
        )
    (output / "index.html").write_text(
        '<!doctype html><html lang="en"><title>NextMove frontend review</title>'
        '<meta name="viewport" content="width=device-width"><style>'
        "body{font:16px -apple-system,Helvetica,Arial;padding:20px;color:#111;background:#f5f5f7}"
        ".gallery{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:20px}"
        "figure{margin:0}img{width:100%;height:205px;object-fit:cover;object-position:top;border:1px solid #ddd;background:white}"
        "figcaption{margin:6px 0}figure a{display:block}</style><h1>NextMove frontend review</h1>"
        "<p>Public pages and a disposable QA workspace at desktop, tablet and mobile widths.</p>"
        '<nav aria-label="Viewport"><a href="#desktop">Desktop</a> · <a href="#tablet">Tablet</a> · <a href="#mobile">Mobile</a></nav>'
        f"<main>{''.join(sections)}</main>"
    )
    problems = [
        row
        for row in result
        if row["viewport"] < row["scroll_width"]
        or row["status"] != 200
        or row["visible_errors"]
    ]
    print(
        f"Captured {len(result)} screenshots. Layout, HTTP or data findings: {len(problems)}"
    )
    for item in problems:
        print(item)


if __name__ == "__main__":
    asyncio.run(main())
