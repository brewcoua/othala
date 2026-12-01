# failover

When a Pi run ends on a usage-limit error, this extension switches to the next model of the same chain
on another provider and continues the session. Pi keeps the whole conversation across a model switch,
so the new model picks the task up where the old one stopped.

`~/.pi/agent/failover.json`, written by the config module's merge:

```json
{
  "chains": [
    ["github-copilot/claude-opus-5.5", "opencode-go/kimi-k3", "ollama/qwen3-coder"],
    ["github-copilot/gpt-6.1", "opencode-go/glm-5.1", "ollama/qwen3-coder"]
  ],
  "cooldownMinutes": 60
}
```

A chain lists equivalent models, `provider/id`, in order of preference. On a usage-limit error (the
error message matches one of `patterns`: `rate limit`, `quota`, `429`, `exhausted`…), the provider that
failed is skipped for `cooldownMinutes`. The rest of the chain is tried in order, wrapping round to its
start, skipping providers that are cooling down and models without credentials. The first model
`pi.setModel` accepts gets a note in the session and one continuation. Pi's own retries run first:
this acts in `agent_before_settle`, after them.

`/failover` shows the current model's chain and the providers cooling down.

```bash
node --test pi/extensions/failover/failover.test.ts
```
