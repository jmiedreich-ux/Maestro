"""Run with python -m v2.tests.ui_check /path/to/office.db on the isolated Linux test host."""
import asyncio
from pathlib import Path
import re
import sys
import tempfile

from playwright.async_api import async_playwright, expect

from .browser_path import run
from .scenarios import scenario
from .standin import Fixture, blocks, command, reply


def browser_scenario(body):
    # Pace a real command so the browser can interact with the expanding row.
    if blocks(body, "user")[-1] == "Stream 50000 lines" and reply(body) != "Command returned.":
        return command(body, "for i in $(seq 0 49); do seq $((i*1000+1)) $((i*1000+1000)); sleep 0.06; done")
    return scenario(body)


async def long_output(page, area, status):
    await area.fill("Stream 50000 lines")
    await page.locator("#tc-form [type=submit]").click()
    active = page.locator("#tc-log .v2-running").filter(has_text="seq 0 49")
    await expect(active).to_be_visible(timeout=15000)
    key = await active.get_attribute("data-stable")
    bubble = page.locator(f'#tc-log article[data-stable="{key}"]')
    step = bubble.locator(".v2-step").filter(has_text="seq 0 49")
    await step.locator("summary").click()
    output = step.locator("pre")
    await expect(output).to_be_visible()
    draft = "Still typing while the command runs"
    await area.fill(draft, timeout=1500)
    await expect(area).to_have_value(draft)
    await expect(status).to_contain_text("Working", timeout=1000)
    await expect(bubble).to_have_attribute("data-msg", re.compile(".+"), timeout=30000)
    expected = "".join(f"{n}\n" for n in range(1, 50001))
    tail = await output.text_content()
    assert tail == expected[-65536:], ("unexpected output tail length", len(tail))
    async with page.expect_response(lambda r: "/output/" in r.url and r.request.method == "GET") as fetched:
        await step.locator("[data-v2-output]").click()
    assert (await fetched.value).ok
    await expect(step.locator("[data-v2-output]")).to_have_count(0, timeout=15000)
    full = await output.text_content()
    assert full == expected, ("unexpected full output length", len(full))
    await expect(area).to_have_value(draft)
    await step.locator("summary").click()
    await expect(output).to_be_hidden()
    assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    print("PASS Chromium", page.viewport_size["width"], "50000 lines, live typing, 64 KiB tail and full fetch")


async def browser_check(origin, room, secret):
    url = origin + "/#messages/" + room.split(".")[-1] + "/all"
    shell = Path.home()/".cache/ms-playwright/chromium_headless_shell-1243"
    options = {"executable_path": str(next(shell.rglob("chrome-headless-shell")))} if shell.exists() else {}
    async with async_playwright() as p:
        browser = await p.chromium.launch(**options)
        try:
            for width, height, phone in [(1366, 800, False), (390, 844, True)]:
                context = await browser.new_context(viewport=dict(width=width, height=height),
                                                    is_mobile=phone, has_touch=phone)
                response = await context.request.post(
                    origin + "/api/v1/sessions", headers={"Origin": origin, "X-Maestro": "1"},
                    data={"username": "tester", "password": secret})
                assert response.ok, response.status
                page = await context.new_page()
                errors = []
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                await page.goto(url)
                area = page.locator("#tc-form textarea")
                await expect(area).to_be_editable(timeout=15000)
                status = page.locator("#tc-thread .v2-status")
                await expect(status).to_be_visible()
                await expect(page.locator("[data-msg] .v2-items").last).to_be_attached()
                await area.fill("Stream a command")
                await page.locator("#tc-form [type=submit]").click()
                active = page.locator("#tc-log .v2-running").filter(has_text="echo first")
                await expect(active).to_be_visible(timeout=15000)
                key = await active.get_attribute("data-stable")
                bubble = page.locator(f'#tc-log article[data-stable="{key}"]')
                command = bubble.locator(".v2-step").filter(has_text="echo first")
                await expect(status).to_contain_text("Working")
                await expect(status.get_by_role("button", name="Stop", exact=True)).to_be_enabled()
                await command.locator("summary").click()
                await expect(command.locator("pre")).to_contain_text("first")
                await area.fill("Keep this draft while the answer arrives")
                await expect(bubble).to_have_attribute("data-msg", re.compile(".+"), timeout=15000)
                await expect(bubble).to_have_count(1)
                await expect(bubble).to_contain_text("Command returned.")
                await expect(command.locator("summary")).to_contain_text("Passed")
                await expect(command.locator("pre")).to_be_visible()
                await expect(command.locator("pre")).to_contain_text("second")
                await expect(area).to_have_value("Keep this draft while the answer arrives")
                await expect(status).to_contain_text("Idle")
                assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                await page.reload()
                await expect(command.locator("summary")).to_contain_text("Passed", timeout=15000)
                await command.locator("summary").click()
                await expect(command.locator("pre")).to_contain_text("second")
                await long_output(page, area, status)
                await area.fill("Approve a command from the chat")
                await page.locator("#tc-form [type=submit]").click()
                approval = page.locator("#tc-thread .v2-request")
                await expect(approval).to_contain_text("approval-confirmed", timeout=15000)
                await expect(approval).to_contain_text("Run this command?")
                assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                await approval.get_by_role("button", name="Allow once", exact=True).click()
                await expect(approval).to_have_count(0)
                await expect(status).to_contain_text("Idle", timeout=15000)
                await status.locator(".v2-tools summary").click()
                await status.locator("[data-v2-control=terminal]").click()
                await page.get_by_role("button", name="Show command").click()
                await expect(page.locator(".v2-terminal")).to_contain_text("codex resume")
                print("PASS Chromium", width, "full approval, allow once and terminal handoff")
                assert not errors, errors
                await context.close()
                print("PASS Chromium", width, "live command, draft, completion, history and layout")
        finally:
            await browser.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, Fixture() as fixture:
        fixture.server.script = browser_scenario
        asyncio.run(run(Path(tmp), Path(sys.argv[1]), fixture, browser_check))
