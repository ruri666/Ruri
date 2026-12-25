---
name: mobile-preferences
description: Configure and trial authorized Android application and chat collection, then write preferences through the primary plugin.
---

Use the [settings page](../../README.md) to select Android apps, QQ or WeChat and set their reading scope. It detects authorized devices and can try the chosen client using the current form. Keep the phone unlocked. The normal collection follows the same settings and writes to the active persona. Android recent-app filters use the package's first install date.

`phone_chat.py` takes UI Automator snapshots, opens visible conversation rows when message reading is selected, and filters loaded messages by time and speaker. iPhone live-client collection is currently unavailable.
