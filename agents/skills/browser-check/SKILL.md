---
name: browser-check
description: "Check a web page or UI change in a browser: does it render, console errors, click through a flow, screenshot. Paseo's browser tools first; headless Playwright otherwise."
license: MIT
---

# browser-check

Look at the page after a UI change instead of assuming it renders. Start the dev server as a
background shell command first, and stop it when done.

## Paseo's browser tools (preferred)

Under Paseo with browser automation on, the `browser_*` tools drive a tab in Paseo's browser, where
the user can watch:

1. `browser_new_tab` with the URL; keep the `browserId` it returns.
2. `browser_snapshot`: the page as an accessibility tree with refs (`@e3`). Read it before acting;
   refs expire when the page changes.
3. `browser_click`, `browser_fill`, `browser_type`, `browser_select`, `browser_keypress` by ref, then
   `browser_wait` for the text or URL the step should produce, then snapshot again.
4. `browser_logs` for console errors and failed requests; `browser_screenshot` to cite;
   `browser_resize` for a phone viewport.
5. `browser_close_tab` the tabs you opened.

Tabs you open have no user logins. A tab the user opened carries their real session: act in it only
as asked.

## Headless Playwright (outside Paseo, or for a scripted check)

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
