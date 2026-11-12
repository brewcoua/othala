# Background subagents stay OFF. The gateway's Ollama Cloud plan allows three
# concurrent requests in total, so backgrounding lets research stack a second
# round on top of slots the first round still holds, and every request retries
# with backoff until it times out. Foreground fan-out blocks, which is what
# keeps the concurrency count honest. Raise this only on a plan with more slots.
export OPENCODE_EXPERIMENTAL_BACKGROUND_SUBAGENTS=false
