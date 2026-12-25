// Exercise the exact MCP client bundled with the installed DeepSeek Harness.
// Run using Electron's Node mode; does not modify the dsh profile.
const path = require('node:path');
const { createRequire } = require('node:module');
const runtimeRequire = createRequire(path.join(process.argv[2], 'resources', 'app.asar', 'dsh', 'package.json'));
const { Client } = runtimeRequire('@modelcontextprotocol/client');
const { StdioClientTransport } = runtimeRequire('@modelcontextprotocol/client/stdio');

(async () => {
  const client = new Client({ name: 'artificial-life-dsh-verification', version: '0.2.0' });
  const transport = new StdioClientTransport({
    command: process.argv[3],
    args: ['-m', 'artificial_life.mcp_server', '--root', process.argv[4]],
  });
  try {
    await client.connect(transport);
    const tools = await client.listTools();
    const created = await client.callTool({ name: 'activity_create', arguments: { activity_id: 'dsh-test', name: 'dsh test' } });
    const turn = await client.callTool({ name: 'dialogue_begin', arguments: { text: 'dsh marker', conversation_id: 'dsh' } });
    const committed = await client.callTool({ name: 'dialogue_commit', arguments: { turn_id: turn.structuredContent.turn_id, reply: 'dsh host response' } });
    if (created.isError || committed.isError || committed.structuredContent.agent.text !== 'dsh host response') throw new Error('dsh tool call failed');
    console.log(JSON.stringify({ client: 'dsh bundled MCP v2 client', tools: tools.tools.length, activity: created.structuredContent.activity_id, dialogue: 'PASS' }));
  } finally {
    await client.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
