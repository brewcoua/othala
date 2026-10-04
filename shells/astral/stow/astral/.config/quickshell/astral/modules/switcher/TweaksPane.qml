// The Tweaks tab: the [overrides] sections of ~/.config/othala/local.toml,
// as controls.
//
// An override sits on top of whichever theme is active and survives switching
// to another one — that is what makes it a machine setting rather than part
// of a theme. Reset drops the lot and hands every decision back to the themes.
//
// Nothing here is written by the shell: each chip runs `othala theme set`,
// which rewrites only the override sections and leaves the rest of local.toml
// — comments, ordering and all — exactly as it found it (SPECS.md §9).

import QtQuick
import qs.services
import qs.components

Flickable {
    id: root

    contentWidth: root.width
    contentHeight: rows.implicitHeight
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    Column {
        id: rows

        width: root.width
        spacing: Theme.padding.normal

        TweakRow {
            width: rows.width
            label: "Corner radius"
            key: "shape.radius"
            options: [
                {
                    text: "Square",
                    value: 0
                },
                {
                    text: "4",
                    value: 4
                },
                {
                    text: "8",
                    value: 8
                },
                {
                    text: "12",
                    value: 12
                },
                {
                    text: "16",
                    value: 16
                },
                {
                    text: "24",
                    value: 24
                }
            ]
        }

        TweakRow {
            width: rows.width
            label: "Gap"
            key: "shape.gap"
            options: [
                {
                    text: "None",
                    value: 0
                },
                {
                    text: "4",
                    value: 4
                },
                {
                    text: "8",
                    value: 8
                },
                {
                    text: "12",
                    value: 12
                },
                {
                    text: "16",
                    value: 16
                }
            ]
        }

        TweakRow {
            width: rows.width
            label: "Border"
            key: "shape.border"
            options: [
                {
                    text: "None",
                    value: 0
                },
                {
                    text: "1",
                    value: 1
                },
                {
                    text: "2",
                    value: 2
                },
                {
                    text: "3",
                    value: 3
                }
            ]
        }

        TweakRow {
            width: rows.width
            label: "Blur"
            key: "shape.blur"
            options: [
                {
                    text: "On",
                    value: true
                },
                {
                    text: "Off",
                    value: false
                }
            ]
        }

        TweakRow {
            width: rows.width
            label: "Opacity"
            key: "shape.opacity"
            options: [
                {
                    text: "Solid",
                    value: 1
                },
                {
                    text: "0.95",
                    value: 0.95
                },
                {
                    text: "0.9",
                    value: 0.9
                },
                {
                    text: "0.8",
                    value: 0.8
                }
            ]
        }

        TweakRow {
            width: rows.width
            label: "Bar edge"
            key: "layout.bar"
            options: [
                {
                    text: "Top",
                    value: "top"
                },
                {
                    text: "Bottom",
                    value: "bottom"
                },
                {
                    text: "Left",
                    value: "left"
                },
                {
                    text: "Right",
                    value: "right"
                }
            ]
        }

        TweakRow {
            width: rows.width
            label: "Density"
            key: "layout.density"
            options: [
                {
                    text: "Comfortable",
                    value: "comfortable"
                },
                {
                    text: "Compact",
                    value: "compact"
                }
            ]
        }

        TweakRow {
            width: rows.width
            label: "Font size"
            key: "fonts.size"
            options: [
                {
                    text: "11",
                    value: 11
                },
                {
                    text: "12",
                    value: 12
                },
                {
                    text: "13",
                    value: 13
                },
                {
                    text: "14",
                    value: 14
                },
                {
                    text: "15",
                    value: 15
                }
            ]
        }

        TweakRow {
            width: rows.width
            label: "Colours"
            key: "match_wallpaper"
            fallback: "Theme's own"
            options: [
                {
                    text: "Match the wallpaper",
                    value: true
                },
                {
                    text: "Use the scheme",
                    value: false
                }
            ]
        }

        Item {
            width: rows.width
            height: Theme.padding.normal
        }

        Row {
            spacing: Theme.padding.normal

            Chip {
                text: "Reset every tweak"
                glyph: Icons.undo
                enabled: Themes.tweaked
                onClicked: Themes.resetTweaks()
            }

            StyledText {
                anchors.verticalCenter: parent.verticalCenter
                visible: !Themes.tweaked
                text: "Nothing is overridden."
                color: Theme.c.on_surface_dim
            }
        }
    }
}
