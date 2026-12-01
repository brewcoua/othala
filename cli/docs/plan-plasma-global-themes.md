# Native Plasma themes and module dependencies

Implemented, except the checks that need a live Plasma session (see Open checks).
This replaces the appearance and theme-switching design in the earlier Plasma plan. The module dependency work can land independently. [Earlier
Plasma plan](plan-plasma.md)

## End state

Othala installs four native Plasma Global Themes during setup. Choose one in
**System Settings → Global Theme**. Use **Choose what to apply → Colors** to take
the palette on its own. Leave **Desktop layout** unchecked to keep your current
panels, docks, and widgets. Enabling it replaces the desktop layout with the
shared Othala layout. [KDE Global Theme handbook](https://docs.kde.org/stable_kf6/en/plasma-workspace/kcontrol/lookandfeel/) · [Plasma component picker](https://github.com/KDE/plasma-workspace/blob/master/kcms/lookandfeel/ui/MoreOptions.qml)

Use Plasma's wallpaper picker to change the wallpaper independently. Global
Themes can declare a wallpaper default, and the apply dialog exposes no separate
wallpaper checkbox. The first implementation task checks whether the declared
default takes effect on a fresh desktop and on an existing desktop with a custom
wallpaper. Explain the observed behavior in the user guide. [KDE package content handling](https://raw.githubusercontent.com/KDE/plasma-workspace/v6.8.3/libklookandfeel/klookandfeelmanager.cpp) · [Plasma wallpaper settings](https://docs.kde.org/trunk_kf6/en/plasma-desktop/plasma-desktop/plasma-desktop.pdf#page=15)

Plasma owns desktop appearance and persists the choices. Each app owns its own
palette and settings. Othala continues to install packages, provision fonts, and
link application config on Arch and Fedora. Native Global Theme installation
runs when the Plasma module is enabled.

## 1. Prove the Plasma package in a disposable session

Start with Nocturne on the repository's supported Plasma version. The current
Arch environment has Plasma `6.8.3`. KPackage installed and upgraded the existing
`dev.othala.desktop` package successfully with an isolated `XDG_DATA_HOME` and no
session bus. The new packages and live apply paths still need verification.
[Current package](../../config/modules/desktop/plasma/look-and-feel/dev.othala.desktop/metadata.json)

1. Copy the existing package structure into a staging directory. Give it a new
   `KPlugin.Id`, the `Plasma/LookAndFeel` type in `metadata.json`, a KConfig
   `contents/defaults`, `contents/colors`, `contents/previews/preview.png`,
   and the shared script in `contents/layouts/`. Use ordinary files. Reference
   the installed wallpaper package by ID in `[Wallpaper] Image`. Use the
   repository's current KDE emitter to convert the palette into KDE's format
   while preparing the package. [KDE package structure](https://github.com/KDE/plasma-workspace/blob/Plasma/6.8/shell/packageplugins/lookandfeel/lookandfeel.cpp) · [Current KDE scheme template](../../config/modules/desktop/plasma/emit/kde/Othala.colors.j2)
2. Install the staged package with `kpackagetool6 -t Plasma/LookAndFeel -i PATH`,
   where `PATH` is the package directory. Use `-l` to verify its ID. Update the
   same ID with `-u PATH`. Check that both the label and preview show up in System
   Settings and that the embedded palette can become a named scheme. Add a
   separately installed `.colors` file only if required for it to appear in the
   standalone Colors picker before first use.
3. In the disposable Plasma account, set a custom wallpaper and add a panel
   before testing. Apply Colors alone, then check the palette, wallpaper, panels,
   fonts, cursor, and icon settings. Pick the matching wallpaper from Plasma's
   wallpaper picker and check that the palette and panels persist. Test Desktop
   layout selection last because it replaces panels and widgets. Also test what
   wallpaper Plasma chooses in a fresh account and on a second monitor. Capture
   settings before and after each operation so the release checks can reproduce
   the result.

## 2. Package all four themes and integrate installation

Use the current pairings, including Aurora and Nocturne's shared palette.

| Theme | Proposed package ID | Current scheme | Wallpaper package |
|---|---|---|---|
| Aurora | `dev.othala.aurora.desktop` | `nocturne-dark` | `wallhaven-rrl8rw` |
| Daybreak | `dev.othala.daybreak.desktop` | `daybreak-light` | `wallhaven-1qkod1` |
| Ember | `dev.othala.ember.desktop` | `ember-dark` | `wallhaven-ml96zk` |
| Nocturne | `dev.othala.nocturne.desktop` | `nocturne-dark` | `wallhaven-og3p6m` |

Store the package sources under `config/modules/desktop/plasma/look-and-feel/`.
Keep the panel script in one source and copy it into each package when staging.
Use the KDE colour files and package defaults as the shipping format. Existing
scheme JSON can be conversion input during the cutover. Remove the old registry
when its last consumer moves. Keep font choices, padding, shape, icons, and
cursor outside the packages so switching colours leaves those choices in place.

Replace setup's `index`, `layout`, and `theme` steps with one `themes` step. A
normal setup installs the packages. `othala setup --only themes` installs them
on demand. Fetch the four referenced images through the existing checksum-verified
wallpaper fetcher, and keep `othala assets fetch` available for the wider library.
Update refreshes the installed packages for enabled Plasma machines. The step
works without a running `plasmashell`. Its dry run lists missing assets and
packages to install or upgrade. A rerun skips identical packages and retries any
failed install. Preserved setup progress must still reach the new step even if
the earlier `layout` and `theme` steps were marked complete. [Setup](../othala/cmd_setup.py) · [Setup progress](../othala/cmd_steps.py) · [Wallpaper fetcher](../othala/assets.py)

## 3. Migrate app configuration and retire the appearance engine

1. Move app defaults before removing emitters. Foot, tmux, Neovim, mpv, Starship,
   Taskwarrior, bat, btop, and LibreWolf need working defaults in their own
   formats. Use existing fallback files where available. Update managed includes
   and Zsh's `STARSHIP_CONFIG` path. Where a generated file is still in use, keep
   its existing appearance available as an app-local override and preserve any
   user-owned override or LibreWolf profile CSS. Check both a clean home and an
   upgraded home with generated files and hand edits. Retain the font module's
   provisioning and clarify its label and description. [Current app emitters](../../config/docs/11-settings.md) · [Font module](../../config/modules/tools/theme/module.json)
2. Remove the `theme`, `preset`, `scheme`, and `emit` command families and their
   help and completions when the app defaults and native packages are in place.
   Remove preset apply and catalogue code, theme-state drift checks from `diff`
   and `doctor`, automatic reapply from `update`, and the display-primary theme
   coupling. Remove the four generated preset launchers when the installed files
   still match Othala's generated definitions. Keep the independent update
   launcher as a static module file. [CLI reference](../../docs/cli.md) · [Current launchers](../../config/modules/desktop/plasma/emit/actions/emit.toml)
3. Keep `wallpaper` and `assets` as library tools. Populate `wallpaper list`
   directly from the asset manifest and installed packages. Keep its JSON and
   search contract. Validate removal against the live package definitions and
   protect installed images when the current Plasma selection cannot be checked.
   Keep installing the native wallpaper packages through the existing asset
   transaction path. [Wallpaper commands](../othala/cmd_wallpaper.py)
4. Preserve old `local.toml` fields, saved presets, user schemes, `theme.json`,
   `themes.json`, generated fragments, and transaction backups as user data.
   Stop reading them to apply or infer the current appearance. Keep historical
   reload entries readable and irreversible so existing journals still support
   `txn show`, `txn rollback`, and `heal`. Change the checkout schema and minimum
   CLI version together. Pair the CLI and config when testing recovery and
   downgrades. [Checkout compatibility](../othala/compat.py) · [Transactions](../othala/txn.py)

## 4. Finish the independent module work

The working tree already contains the dependency tree, cascade, and terminal
picker. The four focused test modules passed all 38 tests. Finish the integration
below before treating the work as ready to land. [Module commands](../othala/cmd_module.py) · [Module tests](../tests/test_module_commands.py)

- Render `module list` with prerequisites above their dependents and mark enabled
  modules. Show modules under each of their prerequisites and expand each subtree once.
  Preserve `mod` and the existing `--json` fields and ordering. Use the same graph
  validation for both outputs. Make platform availability consistent with
  prerequisites in the tree, add picker, and setup picker.
- `module add claude` enables its prerequisites first. `module rm agents`
  reports and disables enabled dependents before `agents`. Independent
  prerequisites such as `git` and `zsh` stay enabled. Keep removal order,
  service handling, per-module transactions, and the mutation lock. Move the
  generic `UsageError` out of the retired theme helpers.
- With a terminal, omitted module names open the existing multi-select. Supplied
  names skip that picker. `--no-input`, `--yes`, CI, and non-terminal input keep
  it suppressed and omitted names yield exit 2. Cancellation and an empty
  selection make no changes. Setup's selection declares a desired set. Retaining
  a child keeps its prerequisites selected, so show the implied modules before
  applying the choice.
- Test cross-layer and shared prerequisites, invalid graphs, unavailable
  prerequisites, cancellation, empty selection, explicit names, scripted
  invocations, and cascade order for service shutdown and unlink. Update the
  CLI reference and the module removal guide. [Module removal guide](../../config/docs/02-stow.md)

## 5. Release checks and recovery

| Check | Acceptance |
|---|---|
| Package validation | All four IDs, previews, palettes, layout scripts, and wallpaper references validate. Repeated install is a no-op, upgrade keeps the same IDs, and a dry run makes no writes. Replace the old preset-based CI checks and pre-commit triggers, and update the palette checks to cover the new app-local files. |
| Plasma session | Theme packages appear in System Settings. Colours alone preserve the custom desktop layout and app settings. Wallpaper and layout behavior matches the guide on fresh and existing desktops. Setup and update leave the selected appearance in place. |
| Existing installation | The first upgraded setup reaches `themes`. Existing app configs and user overrides work, legacy user files remain readable on disk, and historical journals still display and roll back. |
| Fedora and headless | Ordinary package provisioning and app defaults work without Plasma. A dry run and package installation on a Plasma machine can run from a TTY. |
| CLI regression | Run ruff lint and format checks, ty, and `uv run --locked python tests/run.py` from `cli/`. Run `.ci/check.sh` from the repository root with the new package checks. |

Before testing a native layout on an account worth keeping, back up its Plasma
configuration. If the migration needs to be rolled back, restore the matching
older CLI and checkout together. Keep the old packages and appearance data until
the user has verified the new installation. Restore a changed panel layout from
the Plasma backup. Remove a new package by its exact ID after choosing a different
active theme in System Settings.

Update the CLI reference, config specification, Plasma and bootstrap guides, and
app module READMEs with the observed behavior before release. [Configuration
specification](../../config/SPECS.md) · [Plasma guide](../../config/docs/20-plasma.md) · [Bootstrap guide](../../config/docs/01-bootstrap.md)

## Open checks

Step 1.3 and the Plasma session row of step 5 need a disposable Plasma account and were not run:

- Colors alone keeps a custom wallpaper, the panels, fonts, cursor and icons.
- Which wallpaper Plasma picks from `[Wallpaper] Image` on a fresh account, on an existing
  desktop with a custom wallpaper, and on a second monitor. Write the result into the Plasma guide.
- Desktop layout replaces the panels with the shared layout.
- The four packages show their label and preview in System Settings, and their schemes appear
  in the standalone Colors picker before first use.
- A first `othala update` on an existing installation reaches `themes`, removes the untouched
  preset launchers, and leaves the selected appearance alone.

`kpackagetool6 -i`, `-u` and `-l` accept all four packages in an isolated `XDG_DATA_HOME` with
no session bus. The minimum CLI version in `config/othala.toml` stays `>=0.24.0`: the schema
bump to 9 already sends an older binary to `othala self update`.
