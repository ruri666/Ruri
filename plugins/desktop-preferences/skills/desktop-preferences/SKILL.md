---
name: desktop-preferences
description: Open the settings page to collect selected sources and write concise preferences to the active lifecycle persona.
---

Open the local page with `python -X utf8 preferences.py settings --open` from the plugin root. The user chooses each source, its reading depth and the model in the browser, then clicks 「开始采集并写入记忆」. The page handles collection, one synthesis call, the lifecycle write and readback. Android device detection and trial reads are in the same page. See [the plugin README](../../README.md) for usage and code routing.

For a host that explicitly needs a programmatic run, `workflow.mjs` exposes `startWorkflow` and `finishWorkflow`, or `runPreferences` with a model callback. Omit sources and depth to use the saved page settings. The returned synthesis contract supplies the evidence IDs. Return one concise Chinese sentence per preference. Put its reasoning and confidence in the run fields. Finish in the same invocation.
