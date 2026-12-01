# Harness notes: Pi

- **No subagents.** Delegate through Paseo with the profiles in the `dispatch` skill; without
  Paseo, do the work yourself.
- **Code mode is on.** When a step needs several tool calls whose inputs are known up front
  (reading a set of files, a search then the files it found), make them in one `codemode` script.
  Make single calls when each depends on judging the previous result.
- **Guardrails.** Deny rules, then a classifier, then the user decide each call. A refusal is final
  for that action: do not rephrase the command to get around it.
- **Failover.** When a provider runs out, the session continues on another model, which may be from
  another family. Keep the task's state in the conversation (plan, done, remaining) so the next
  model can pick it up.
- **Context.** The models range from 200k to 1M tokens; the large ones compact at 300k. On a small
  one, read selectively: search first, then only the lines you need.
- **Prompts:** `/simplify`, `/writing-skills`.
