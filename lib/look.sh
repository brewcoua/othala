# shellcheck shell=bash
#
# The look engine: resolve a look into ~/.local/state/othala/look.json, run
# every emitter against it, fire the reload hooks. SPECS.md §3.
#
# Resolution order (SPECS.md §3.4):
#   looks/<name>/look.json
#     → schemes/<scheme>.json, optionally overlaid with matugen
#       → [overrides] in ~/.config/othala/local.toml
#         → ~/.local/state/othala/look.json

# The role vocabulary (SPECS.md §3.2). Every scheme defines all of it and
# every emitter may rely on all of it; a scheme missing one fails here rather
# than producing an unreadable widget somewhere nobody looks.
OTHALA_ROLES='[
  "base", "surface", "surface_alt", "overlay",
  "on_surface", "on_surface_dim",
  "primary", "on_primary", "secondary", "on_secondary", "tertiary", "accent",
  "success", "warning", "error", "on_error",
  "border", "border_active",
  "ansi0", "ansi1", "ansi2", "ansi3", "ansi4", "ansi5", "ansi6", "ansi7",
  "ansi8", "ansi9", "ansi10", "ansi11", "ansi12", "ansi13", "ansi14", "ansi15"
]'

look_state_file() {
    printf '%s' "$OTHALA_STATE_DIR/look.json"
}

look_names() {
    find "$OTHALA_ROOT/looks" -mindepth 2 -maxdepth 2 -name look.json 2>/dev/null |
        sed -e 's|/look\.json$||' -e 's|.*/||' | sort
}

# These print a path and fail rather than calling die: die inside a command
# substitution only kills the subshell, and the caller carries on with an
# empty string.
look_file() {
    local file="$OTHALA_ROOT/looks/$1/look.json"
    [ -r "$file" ] || return 1
    printf '%s' "$file"
}

scheme_file() {
    local file="$OTHALA_ROOT/schemes/$1.json"
    [ -r "$file" ] || return 1
    printf '%s' "$file"
}

# Name of the look to act on when none is given: the active one, else the
# machine's default from local.toml.
look_active() {
    local state
    state="$(look_state_file)"
    [ -r "$state" ] && jq -r '.look // empty' "$state" 2>/dev/null
}

look_default() {
    local name
    name="$(look_active)"
    [ -n "$name" ] || name="$(local_toml_json | jq -r '.look // empty')"
    [ -n "$name" ] || die "no look is active and local.toml names none; run othala look use <name>"
    printf '%s' "$name"
}

# --- local.toml ------------------------------------------------------------
#
# ~/.config/othala/local.toml is this machine's file and nothing else reads
# it, so othala parses the subset it documents (SPECS.md §9) rather than
# taking a TOML library as a dependency: [section] and [a.b] headers, and
# `key = value` where value is a string, a number, a boolean or a flat array.
local_toml_json() {
    local file="$OTHALA_CONFIG_DIR/local.toml"
    if [ ! -r "$file" ]; then
        printf '{}'
        return 0
    fi

    awk '
        function trim(s) { sub(/^[ \t]+/, "", s); sub(/[ \t]+$/, "", s); return s }
        {
            line = $0
            sub(/\r$/, "", line)
            t = trim(line)
            if (t == "" || substr(t, 1, 1) == "#") next
            if (t ~ /^\[.*\]$/) {
                section = substr(t, 2, length(t) - 2)
                gsub(/[ \t"'"'"']/, "", section)
                next
            }
            eq = index(t, "=")
            if (eq == 0) { printf("!\t%d\n", NR); next }
            key = trim(substr(t, 1, eq - 1))
            gsub(/["'"'"']/, "", key)
            val = trim(substr(t, eq + 1))
            if (substr(val, 1, 1) == "\"") {
                rest = substr(val, 2)
                p = index(rest, "\"")
                if (p == 0) { printf("!\t%d\n", NR); next }
                val = "\"" substr(rest, 1, p - 1) "\""
            } else {
                h = index(val, "#")
                if (h > 0) val = trim(substr(val, 1, h - 1))
                if (val ~ /^'"'"'.*'"'"'$/) val = "\"" substr(val, 2, length(val) - 2) "\""
            }
            printf("%s\t%s\n", (section == "" ? key : section "." key), val)
        }
    ' "$file" | jq -R -s --arg file "$file" '
        split("\n") | map(select(length > 0))
        | reduce .[] as $line ({};
            ($line | split("\t")) as $kv
            | if $kv[0] == "!"
              then error("\($file): line \($kv[1]) is not key = value")
              else setpath($kv[0] | split("."); ($kv[1] | fromjson))
              end)
    ' || die "could not read $file; see SPECS.md §9 for the supported syntax"
}

# --- colours ---------------------------------------------------------------

# Resolve a scheme file into a flat role → #rrggbb map. A role may name a
# palette key or carry a literal hex value.
scheme_colors() {
    local file="$1"
    jq -e --argjson roles "$OTHALA_ROLES" '
        (.palette // {}) as $p
        | (.roles // {}) as $r
        | ([$p | to_entries[] | select(.value | test("^#[0-9a-fA-F]{6}$") | not) | .key]) as $badhex
        | if ($badhex | length) > 0
          then error("palette entries are not #rrggbb: " + ($badhex | join(", ")))
          else . end
        | ([$roles[] | select($r[.] == null)]) as $missing
        | if ($missing | length) > 0
          then error("missing role(s): " + ($missing | join(", ")))
          else
            reduce $roles[] as $role ({};
              ($r[$role]) as $v
              | if ($v | test("^#[0-9a-fA-F]{6}$"))
                then .[$role] = ($v | ascii_downcase)
                elif ($p[$v] // null) != null
                then .[$role] = ($p[$v] | ascii_downcase)
                else error("role \($role) references unknown palette key \"\($v)\"")
                end)
          end
    ' "$file" || die "scheme $file is invalid (SPECS.md §3.2)"
}

# Derive roles from a wallpaper. matugen supplies the Material 3 roles; the
# base scheme keeps success, warning and ansi0-15, because matugen's own
# base16 block is a set of near-greys and would leave a terminal unreadable.
#
# Material 3 offers three accent hues, and othala's vocabulary has four, so
# accent follows the tertiary tone. In a dark scheme the *_fixed_dim variants
# collapse onto their base role, which is why accent is not primary_fixed_dim.
matugen_colors() {
    local image="$1" mode="$2" json
    require_cmd matugen
    json="$(matugen image "$image" --json hex --dry-run --quiet \
        --mode "$mode" --prefer saturation 2>/dev/null)" ||
        die "matugen could not derive colours from $image"

    printf '%s' "$json" | jq -e --arg mode "$mode" '
        .colors as $c
        | def pick($k): ($c[$k][$mode].color // error("matugen output has no \($k)"));
        {
          base:           pick("background"),
          surface:        pick("surface_container_low"),
          surface_alt:    pick("surface_container_high"),
          overlay:        pick("surface_container_highest"),
          on_surface:     pick("on_surface"),
          on_surface_dim: pick("on_surface_variant"),
          primary:        pick("primary"),
          on_primary:     pick("on_primary"),
          secondary:      pick("secondary"),
          on_secondary:   pick("on_secondary"),
          tertiary:       pick("tertiary"),
          accent:         pick("tertiary_fixed_dim"),
          error:          pick("error"),
          on_error:       pick("on_error"),
          border:         pick("outline_variant"),
          border_active:  pick("primary")
        } | with_entries(.value |= ascii_downcase)
    ' || die "could not read matugen output for $image"
}

# --- wallpapers ------------------------------------------------------------

wallpaper_manifest() {
    printf '%s' "$OTHALA_ROOT/assets/wallpapers.json"
}

# Where a wallpaper id lives once assets have been fetched. Empty and
# non-zero when the file is not on this machine yet.
wallpaper_path() {
    local id="$1" candidate
    for candidate in "$OTHALA_DATA_DIR/wallpapers/$id".*; do
        if [ -f "$candidate" ]; then
            printf '%s' "$candidate"
            return 0
        fi
    done
    return 1
}

# --- resolution ------------------------------------------------------------

# look_resolve <name> [wallpaper-path]
# Prints the resolved state. An explicit wallpaper path bypasses the manifest,
# which is what `othala look wallpaper <file>` uses.
look_resolve() {
    local name="$1" forced="${2-}"
    local look look_path overrides merged scheme_name scheme variant colors
    local wallpaper_id wallpaper_file wallpaper_json override state

    look_path="$(look_file "$name")" || die "no look named $name (try: othala look list)"
    look="$(cat "$look_path")"
    overrides="$(local_toml_json | jq '.overrides // {}')"
    merged="$(printf '%s' "$look" |
        jq --argjson o "$(printf '%s' "$overrides" | jq 'del(.colors)')" '. * $o')"

    scheme_name="$(printf '%s' "$merged" | jq -r '.scheme // empty')"
    [ -n "$scheme_name" ] || die "look $name names no scheme"
    scheme="$(scheme_file "$scheme_name")" ||
        die "look $name names scheme $scheme_name, which is not in $OTHALA_ROOT/schemes"
    variant="$(jq -r '.variant // "dark"' "$scheme")"
    colors="$(scheme_colors "$scheme")"

    wallpaper_id="$(printf '%s' "$merged" | jq -r '.wallpaper // empty')"
    wallpaper_file=""
    wallpaper_json=null
    override=false
    if [ -n "$forced" ]; then
        # `othala look wallpaper <path>`: a file, not a manifest id.
        [ -f "$forced" ] || die "no such wallpaper: $forced"
        wallpaper_file="$(readlink -f "$forced")"
        wallpaper_id="$(basename "$wallpaper_file")"
        wallpaper_id="${wallpaper_id%.*}"
        wallpaper_json="$(jq -n --arg p "$wallpaper_file" '$p')"
        override=true
    elif [ -n "$wallpaper_id" ]; then
        jq -e --arg id "$wallpaper_id" 'has($id)' "$(wallpaper_manifest)" >/dev/null ||
            die "look $name references wallpaper $wallpaper_id, which is not in assets/wallpapers.json"
        if wallpaper_file="$(wallpaper_path "$wallpaper_id")"; then
            wallpaper_json="$(jq -n --arg p "$wallpaper_file" '$p')"
        else
            wallpaper_file=""
            log_warn "wallpaper $wallpaper_id is not installed under $OTHALA_DATA_DIR/wallpapers; colours still apply"
        fi
    fi

    if [ "$(printf '%s' "$merged" | jq -r '.match_wallpaper // false')" = true ]; then
        [ -n "$wallpaper_file" ] ||
            die "look $name matches colours to its wallpaper, but $wallpaper_id is not on this machine"
        colors="$(jq -n --argjson a "$colors" \
            --argjson b "$(matugen_colors "$wallpaper_file" "$variant")" '$a * $b')"
    fi

    colors="$(jq -n --argjson a "$colors" \
        --argjson b "$(printf '%s' "$overrides" | jq '.colors // {}')" '$a * $b')"
    printf '%s' "$colors" | jq -e --argjson roles "$OTHALA_ROLES" '
        [to_entries[] | select(.value | test("^#[0-9a-fA-F]{6}$") | not) | .key] as $bad
        | if ($bad | length) > 0
          then error("resolved colours are not #rrggbb: " + ($bad | join(", ")))
          else . end' >/dev/null || die "look $name resolved to invalid colours"

    state="$(printf '%s' "$merged" | jq \
        --arg look "$name" \
        --arg scheme "$scheme_name" \
        --arg variant "$variant" \
        --argjson colors "$colors" \
        --arg wallpaper_id "$wallpaper_id" \
        --argjson wallpaper_path "$wallpaper_json" \
        --arg applied "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" \
        --argjson override "$override" '
        {
          look: $look,
          name: (.name // $look),
          scheme: $scheme,
          variant: $variant,
          match_wallpaper: (.match_wallpaper // false),
          wallpaper: { id: (if $wallpaper_id == "" then null else $wallpaper_id end),
                       path: $wallpaper_path,
                       override: $override },
          colors: $colors,
          shape: (.shape // {}),
          layout: (.layout // {}),
          fonts: (.fonts // {}),
          applied_at: $applied
        }')"

    printf '%s' "$state" | jq -e '
        (.shape | has("radius") and has("gap") and has("border") and has("blur") and has("opacity"))
        and (.fonts | has("ui") and has("mono") and has("size"))
        and (.layout | has("bar"))' >/dev/null ||
        die "look $name is missing shape, fonts or layout fields (SPECS.md §3.1)"

    printf '%s\n' "$state"
}

# Write the resolved state and print the path it went to. Under --dry-run
# that path is a temporary file, so emitters still render something real.
look_write_state() {
    local state="$1" dest tmp
    dest="$(look_state_file)"
    if [ "$DRY_RUN" = 1 ]; then
        tmp="$(mktemp "${TMPDIR:-/tmp}/othala-look.XXXXXX")"
        printf '%s\n' "$state" >"$tmp"
        log_info "would write $dest"
        printf '%s' "$tmp"
        return 0
    fi
    mkdir -p "$(dirname "$dest")"
    tmp="$dest.new"
    printf '%s\n' "$state" >"$tmp"
    mv -f "$tmp" "$dest"
    log_info "wrote $dest"
    printf '%s' "$dest"
}

look_emitters() {
    find "$OTHALA_ROOT/emit" -maxdepth 1 -name '*.sh' -type f 2>/dev/null | sort
}

look_emit() {
    local state="$1" emitter
    while IFS= read -r emitter; do
        [ -n "$emitter" ] || continue
        "$emitter" emit "$state" || die "emitter failed: $emitter"
    done < <(look_emitters)
}

look_reload() {
    local state="$1" emitter
    while IFS= read -r emitter; do
        [ -n "$emitter" ] || continue
        "$emitter" reload "$state" || log_warn "reload hook failed: $emitter"
    done < <(look_emitters)
}

# A wallpaper set with `othala look wallpaper` is not part of the look, so
# reapply has to carry it over explicitly or it would snap back.
look_wallpaper_override() {
    local state
    state="$(look_state_file)"
    [ -r "$state" ] || return 0
    jq -r 'if .wallpaper.override == true then (.wallpaper.path // "") else "" end' "$state" 2>/dev/null || true
}

look_apply() {
    local name="$1" wallpaper="${2-}" state state_path
    state="$(look_resolve "$name" "$wallpaper")"
    state_path="$(look_write_state "$state")"
    look_emit "$state_path"
    look_reload "$state_path"
    if [ "$DRY_RUN" = 1 ]; then
        rm -f "$state_path"
        log_info "would apply look $name"
        return 0
    fi
    log_info "look $name applied"
}

# --- command ---------------------------------------------------------------

look_cmd_list() {
    local active name look_json marker
    active="$(look_active || true)"
    while IFS= read -r name; do
        look_json="$(cat "$OTHALA_ROOT/looks/$name/look.json")"
        marker="  "
        [ "$name" = "$active" ] && marker="* "
        printf '%s%-12s %-16s %-16s %s\n' "$marker" "$name" \
            "$(printf '%s' "$look_json" | jq -r '.name // "-"')" \
            "$(printf '%s' "$look_json" | jq -r '.scheme // "-"')" \
            "$(printf '%s' "$look_json" |
                jq -r 'if .match_wallpaper then "\(.wallpaper) (matched)" else (.wallpaper // "-") end')"
    done < <(look_names)
}

look_cmd_show() {
    local state
    state="$(look_state_file)"
    [ -r "$state" ] || die "no look is active; run othala look use <name>"
    if [ "${1-}" = "--json" ]; then
        cat "$state"
        return 0
    fi
    jq -r '
        "look:      \(.name) (\(.look))",
        "scheme:    \(.scheme) [\(.variant)]\(if .match_wallpaper then " matched to wallpaper" else "" end)",
        "wallpaper: \(.wallpaper.path // .wallpaper.id // "none")",
        "shape:     radius \(.shape.radius) gap \(.shape.gap) border \(.shape.border) blur \(.shape.blur) opacity \(.shape.opacity)",
        "fonts:     \(.fonts.ui) / \(.fonts.mono) \(.fonts.size)",
        "applied:   \(.applied_at)",
        "colours:   " + ([.colors | to_entries[] | select(.key | startswith("ansi") | not) | "\(.key)=\(.value)"] | join(" "))
    ' "$state"
}

cmd_look() {
    require_cmd jq
    local sub="${1:-show}"
    shift || true

    case "$sub" in
    list) look_cmd_list ;;
    show) look_cmd_show "$@" ;;
    use)
        [ $# -ge 1 ] || die "usage: othala look use <name>"
        look_apply "$1"
        ;;
    reapply) look_apply "$(look_default)" "$(look_wallpaper_override)" ;;
    wallpaper)
        [ $# -ge 1 ] || die "usage: othala look wallpaper <path>"
        look_apply "$(look_default)" "$1"
        ;;
    *) die "unknown look subcommand: $sub (list, use, show, wallpaper, reapply)" ;;
    esac
}
