---
name: browser-check
description: Check a web page or UI change in a browser: does it render, console errors, click through a flow, screenshot. OpenChamber's browser panel first; headless Playwright otherwise.
license: MIT
---

# browser-check

Look at the page after a UI change instead of assuming it renders. Start the dev server as a
background shell command first, and stop it when done.

## OpenChamber's browser panel (preferred)

In OpenChamber, the `openchamber_web` tool drives the browser panel, where the user can watch.
One action per call:

1. `browser.open` with the URL; the result gives a `tabId` for later actions.
2. `browser.snapshot`: visible text, interactive elements with refs (`e12`), and logged
   errors. Read it before acting; refs last until the next snapshot.
3. `browser.click`, `browser.type`, `browser.select`, `browser.press` by ref, then
   `browser.wait` for the text or element the step should produce, then snapshot again.
4. `browser.capture` saves a screenshot to cite; `browser.resize` checks a mobile viewport.
5. `browser.close` the tabs you opened for checking.

Tabs you open have no user logins. A tab the user opened carries their real session: act in
it only as asked.

## Headless Playwright (outside OpenChamber, or for a scripted check)

A screenshot, to read as an image:

```sh
npx playwright screenshot --viewport-size=1280,800 --full-page http://localhost:5173 /tmp/shot.png
```

Text and console errors, from a script kept outside the project (in a temporary directory with
`pnpm add playwright`):

```js
// check.mjs: node check.mjs <url>
import { chromium } from 'playwright';
const browser = await chromium.launch();
const page = await browser.newPage();
const errors = [];
page.on('console', m => m.type() === 'error' && errors.push(m.text()));
page.on('pageerror', e => errors.push(e.message));
await page.goto(process.argv[2]);
console.log(JSON.stringify({ title: await page.title(), errors }));
await browser.close();
```

"Executable doesn't exist" means the browser build for this Playwright version is missing.
`npx playwright install --only-shell chromium` downloads it (about 100 MB): ask the user first.
`--dry-run` shows what it would fetch.
