// Default applications: which program opens a link, a folder, a picture.
//
// Choices come from the mimeinfo caches, since DesktopEntry does not expose
// its MimeType. `othala bootstrap` sets the image defaults itself, from the
// shell profile's image_apps; this page is how to change them afterwards.
// There is no standard mechanism for a default terminal (xdg-mime has no
// type for it), so it has no row: the terminal is the Hyprland config's.

import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import qs.lib.components
import qs.lib.services
import qs.lib.settings
import qs.lib.settings.apps
import qs.services

SettingsPage {
    id: root

    title: "Default apps"

    readonly property var rows: [
        {
            "title": "Web browser",
            "icon": Icons.browser,
            "mimes": ["x-scheme-handler/http", "x-scheme-handler/https"]
        },
        {
            "title": "Email",
            "icon": Icons.mail,
            "mimes": ["x-scheme-handler/mailto"]
        },
        {
            "title": "File manager",
            "icon": Icons.folder,
            "mimes": ["inode/directory"]
        },
        {
            "title": "Text editor",
            "icon": Icons.textEditor,
            "mimes": ["text/plain"]
        },
        {
            "title": "Images",
            "icon": Icons.photo,
            "mimes": ["image/png", "image/jpeg", "image/webp", "image/gif"]
        },
        {
            "title": "Video",
            "icon": Icons.video,
            "mimes": ["video/mp4", "video/x-matroska", "video/webm"]
        },
        {
            "title": "Music",
            "icon": Icons.music,
            "mimes": ["audio/mpeg", "audio/flac", "audio/ogg"]
        },
        {
            "title": "PDF",
            "icon": Icons.pdf,
            "mimes": ["application/pdf"]
        }
    ]

    // MIME type -> desktop file ids, the user's cache first so that its
    // handlers sort first.
    property var index: ({})

    function parse(): void {
        const out = {};
        for (const file of [user, system]) {
            for (const line of file.text().split("\n")) {
                const at = line.indexOf("=");
                if (at < 0)
                    continue;
                const mime = line.slice(0, at);
                const ids = line.slice(at + 1).split(";").filter(id => id !== "").map(id => id.replace(/\.desktop$/, ""));
                out[mime] = (out[mime] ?? []).concat(ids.filter(id => !(out[mime] ?? []).includes(id)));
            }
        }
        root.index = out;
    }

    FileView {
        id: system

        path: "/usr/share/applications/mimeinfo.cache"
        onLoaded: root.parse()
    }

    FileView {
        id: user

        path: Quickshell.env("HOME") + "/.local/share/applications/mimeinfo.cache"
        onLoaded: root.parse()
    }

    SectionHeader {
        text: "Applications"
    }

    Repeater {
        model: root.rows

        AppRow {
            required property var modelData

            icon: modelData.icon ?? ""
            title: modelData.title
            mimes: modelData.mimes
            index: root.index
        }
    }

    StyledText {
        Layout.fillWidth: true
        Layout.leftMargin: Style.padding.normal
        text: "Terminal has no standard default; the Hyprland config sets it."
        font.pixelSize: Style.fontSizes.small
        color: Theme.c.on_surface_dim
    }
}
