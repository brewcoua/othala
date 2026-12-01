---
name: structured-data
description: "Query or edit JSON, YAML, TOML or XML from the shell: jq, and yq, tomlq, xq (jq syntax). Read a config value, filter API output, change one key."
license: MIT
---

# structured-data

Read structured files with a query, not by reading them whole. The `yq` installed here is
kislyuk/yq: a wrapper that converts YAML to JSON and runs `jq`, so every filter is jq syntax.
It ships `tomlq` for TOML and `xq` for XML. mikefarah/yq syntax (`yq e`, `-o json`) does not
work with it.

## Read

```sh
jq -r '.scripts | keys[]' package.json
jq -c '.[] | select(.status == "failed") | {id, name}' results.json | head -40
yq -r '.jobs | keys[]' .github/workflows/ci.yml
yq -F -r '.description' SKILL.md            # front matter of a Markdown file
tomlq -r '.package.version' Cargo.toml
xq -r '.project.version' pom.xml
jq -r 'paths | map(tostring) | join(".")' big.json | head -60   # the shape of an unknown file
```

`-r` prints raw strings, `-c` one compact line per value. Cap long output with `head`.

## Edit

Never write the output over its own input in one pipe (`jq ... f > f` empties the file).

```sh
jq '.version = "2.0.0"' package.json > tmp.json && mv tmp.json package.json
yq -Y -i '.services.web.image = "app:2"' compose.yml     # -Y keeps comments and styles
tomlq -t -i '.package.version = "0.2.0"' Cargo.toml
```

- `yq -y` writes YAML but drops comments and quoting style; `-Y` keeps them. Use `-Y` for
  files people edit.
- `-i` edits in place with no backup. Check the result with `git diff` after.
- For a one-line change in a file with comments or careful formatting, the edit tool is
  often safer than a round-trip through a parser.
