"""Optional Playwright smoke test against isolated loopback peers."""

import os
import unittest

from playwright.async_api import async_playwright

from network.test_network import Live


class Browser(Live):
    async def test_workforce(self):
        await self.api(
            "POST", "sessions", username="tester", password="Temporary test value"
        )
        lead = (
            await self.api(
                "POST", "agents", 201, name="Arthur", role="Leader", runtime="Codex CLI"
            )
        )["id"]
        dev = (
            await self.api(
                "POST",
                "agents",
                201,
                name="Ada",
                role="Developer",
                runtime="Claude Code CLI",
            )
        )["id"]
        pid = (
            await self.api(
                "POST",
                "projects",
                201,
                name="Maestro Development",
                goal="Improve project communications",
                lead=lead,
                team=[dev],
            )
        )["id"]
        async with async_playwright() as w:
            b = await w.chromium.launch(
                executable_path=os.environ.get("MAESTRO_CHROMIUM")
            )
            p = await b.new_page(viewport={"width": 1340, "height": 860})
            errors = []
            p.on(
                "pageerror",
                lambda e: (print("ERROR", str(e), flush=True), errors.append(str(e))),
            )
            p.on(
                "console",
                lambda m: (
                    print(m.text[:140], flush=True) if m.type == "error" else None
                ),
            )
            p.set_default_timeout(10000)

            async def tab(key):
                await p.click('.tc-tabs a[href="#' + pid + "/" + key + '"]')

            async def btn(op):
                await p.click('[data-talk="' + op + '"]')

            async def send(t):
                await p.fill("#tc-form textarea", t)
                await p.click("#tc-form button")
                await p.wait_for_selector('article:has-text("' + t + '")')

            try:
                await p.goto(self.base)
                await p.fill("[name=username]", "tester")
                await p.fill("[name=password]", "Temporary test value")
                await p.click("button")
                await p.click('.rail a[href="#' + pid + '"]')
                await tab("channels")
                await send("Please keep updates short and easy to read.")
                await btn("thread")
                await send("What needs a decision?")
                await btn("back")
                await p.wait_for_selector("text=1 reply")
                await tab("planning")
                await p.wait_for_selector(".tc-plan")
                await send("Which change should we test first?")
                await btn("draft")
                await p.fill(
                    "dialog textarea", "Verify the planning room stays private."
                )
                await p.click("dialog [type=submit]")
                await p.wait_for_selector("dialog", state="hidden")
                await tab("roadmap")
                await btn("Approve")
                await p.click("dialog [type=submit]")
                await p.wait_for_selector("text=Approved")
                await tab("decisions")
                await btn("decision")
                await p.fill("dialog textarea", "Start with the desktop client.")
                await p.click("dialog [type=submit]")
                await p.wait_for_selector("text=Start with the desktop client.")
                await tab("files")
                await btn("upload")
                await p.set_input_files(
                    "dialog [name=file]",
                    dict(
                        name="outline.md",
                        mimeType="text/markdown",
                        buffer=b"Initial plan",
                    ),
                )
                await p.click("dialog [type=submit]")
                await p.wait_for_selector("text=outline.md")
                async with p.expect_download() as save:
                    await btn("download")
                download = await save.value
                self.assertEqual((await download.path()).read_bytes(), b"Initial plan")
                await tab("team")
                await p.click('a[href="#messages/' + dev + "/" + pid + '"]')
                await p.wait_for_selector("#tc-scope")
                await send("Can we review the private chat?")
                await btn("convert")
                await p.fill("dialog textarea", "Review chat accessibility.")
                await p.click("dialog [type=submit]")
                await p.wait_for_selector("dialog", state="hidden")
                await p.wait_for_selector("text=Assignment created.")
                await p.fill("#tc-form textarea", "Unsent private thought")
                await p.select_option("#tc-scope", "all")
                await p.wait_for_url(self.base + "/#messages/" + dev + "/all")
                await p.wait_for_function(
                    "document.querySelector('#tc-form textarea')?.value === ''"
                )
                await p.select_option("#tc-scope", pid)
                await p.wait_for_function(
                    "document.querySelector('#tc-form textarea')?.value === 'Unsent private thought'"
                )
                await p.set_viewport_size({"width": 390, "height": 844})
                self.assertTrue(
                    await p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                )
                await p.click('nav a[href="#activity"]')
                await p.wait_for_selector("text=Milestone approved")
                self.assertNotIn("private chat", await p.inner_text("#view"))
                await p.click('a[href="#activity/logs"]')
                await p.wait_for_selector("details.tc-item")
                self.assertNotIn("private chat", await p.inner_text("#view"))
                self.assertEqual(errors, [])
            finally:
                await b.close()


if __name__ == "__main__":
    unittest.main(defaultTest="Browser.test_workforce")
