# Artificial Life 0.4.0

This client connects to the DeepSeek Harness lifecycle service at http://127.0.0.1:8770.
The service owns memory, activities, schedule and Heartbeat; client/chat exit never stops it.
Install the Python package and start artificial_life.daemon separately. Generate a machine-local
package with scripts/package_plugins.py to bind an absolute Python executable.

structure_get exposes activity/time memory trees, activity tree, schedule tree and Heartbeat.
lifecycle_control pauses/resumes autonomous work; user dialogue stays available.
Start it with `python -m artificial_life.daemon --engine dsh` (default root D:/memory/dsh).
DSHHost invokes real headless --json for bounded planning, writing and dialogue; the shared
Lifecycle executes registered activity plugins and persists receipts. See docs/deepseek_harness.md.
Codex and direct API hosts remain available; Claude's own Host adapter is future work. Explicit --root/--standalone is passive
MCP debugging, not the independent life service. No client installation is done by this source.
