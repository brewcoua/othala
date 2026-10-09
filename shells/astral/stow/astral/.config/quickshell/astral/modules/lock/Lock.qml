// The lock screen.
//
// WlSessionLock is the Wayland session-lock protocol, not a fullscreen
// window: the compositor blanks every output itself and will keep them
// blanked if this process dies, which is the difference between a lock screen
// and a picture of one.
//
// One PamContext is shared by every surface. Authentication is a property of
// the session, not of the monitor the password happened to be typed on.
//
// The pam stack is `login`, which is what hyprlock's own /etc/pam.d/hyprlock
// includes, so a machine already set up for hyprlock needs nothing new. To
// add a fingerprint, write /etc/pam.d/astral and point `config` at it; see
// the Quickshell pam module documentation.

import QtQuick
import Quickshell
import Quickshell.Wayland
import Quickshell.Services.Pam
import qs.lib.services
import qs.services
import qs.lib.components

Scope {
    id: scope

    property string status: ""
    property bool failed: false
    property bool busy: false

    function submit(password: string): void {
        if (scope.busy || password.length === 0)
            return;
        scope.pending = password;
        scope.busy = true;
        scope.failed = false;
        scope.status = "Checking…";
        if (!pam.start()) {
            scope.busy = false;
            scope.failed = true;
            scope.status = "Could not start authentication";
        }
    }

    property string pending: ""

    PamContext {
        id: pam

        config: "login"

        onPamMessage: {
            if (pam.responseRequired)
                pam.respond(scope.pending);
            else if (pam.message.length > 0)
                scope.status = pam.message;
        }

        onCompleted: result => {
            scope.busy = false;
            scope.pending = "";

            if (result === PamResult.Success) {
                scope.status = "";
                scope.failed = false;
                Session.unlock();
                return;
            }

            scope.failed = true;
            scope.status = result === PamResult.MaxTries ? "Too many attempts" : "Wrong password";
        }

        onError: error => {
            scope.busy = false;
            scope.failed = true;
            scope.status = "Authentication error: " + PamError.toString(error);
        }
    }

    WlSessionLock {
        id: lock

        locked: Session.locked

        onLockedChanged: {
            if (lock.locked) {
                scope.status = "";
                scope.failed = false;
                scope.busy = false;
            }
        }

        WlSessionLockSurface {
            id: surface

            color: Theme.c.base

            // What this screen shows, dimmed. Locking should not look like a
            // different machine.
            readonly property string wallpaper: Theme.wallpaperOn(Theme.d, surface.screen?.name ?? "")

            Image {
                anchors.fill: parent
                visible: surface.wallpaper !== ""
                source: surface.wallpaper === "" ? "" : ("file://" + surface.wallpaper)
                fillMode: Image.PreserveAspectCrop
                asynchronous: true
                cache: false
            }

            Rectangle {
                anchors.fill: parent
                color: Theme.fade(Theme.c.base, 0.65)
            }

            Column {
                id: column

                anchors.centerIn: parent
                width: Math.min(Math.round(parent.width / 3), Math.round(Theme.fontSize * 28))
                spacing: Style.spacing.normal

                StyledText {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: Qt.formatDateTime(clock.date, "HH:mm")
                    font.pixelSize: Math.round(Theme.fontSize * 7)
                    font.weight: Font.Light
                }

                StyledText {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: Qt.formatDateTime(clock.date, "dddd d MMMM")
                    color: Theme.c.on_surface_dim
                    font.pixelSize: Style.fontSizes.large
                }

                Item {
                    width: 1
                    height: Style.spacing.large
                }

                Rectangle {
                    id: pill

                    width: parent.width
                    height: Style.iconSize + 2 * Style.padding.larger
                    radius: Style.rounding.full
                    color: Theme.fade(Theme.c.surface, Theme.alpha)
                    border.width: scope.failed ? Math.max(2, Theme.border) : 0
                    border.color: Theme.c.error

                    Glyph {
                        id: padlock

                        anchors.left: parent.left
                        anchors.leftMargin: Style.padding.larger
                        anchors.verticalCenter: parent.verticalCenter
                        text: Icons.lock
                        fill: scope.busy ? 1 : 0
                        color: scope.failed ? Theme.c.error : Theme.c.primary
                    }

                    TextInput {
                        id: field

                        anchors.left: padlock.right
                        anchors.leftMargin: Style.spacing.small
                        anchors.right: parent.right
                        anchors.rightMargin: Style.padding.larger
                        anchors.verticalCenter: parent.verticalCenter

                        echoMode: TextInput.Password
                        passwordCharacter: "•"
                        color: Theme.c.on_surface
                        selectionColor: Theme.c.primary
                        selectedTextColor: Theme.c.on_primary
                        font.family: Theme.fontMono
                        font.pixelSize: Style.fontSizes.larger
                        enabled: !scope.busy
                        focus: true

                        onAccepted: {
                            scope.submit(field.text);
                            field.text = "";
                        }

                        // The surface is created when the screen locks, so
                        // this is the moment to take focus.
                        Component.onCompleted: field.forceActiveFocus()

                        StyledText {
                            anchors.verticalCenter: parent.verticalCenter
                            visible: field.text.length === 0 && !scope.busy
                            text: "Password"
                            color: Theme.c.on_surface_dim
                            font.pixelSize: field.font.pixelSize
                        }
                    }
                }

                StyledText {
                    id: message

                    anchors.horizontalCenter: parent.horizontalCenter
                    visible: message.text.length > 0
                    text: scope.status
                    color: scope.failed ? Theme.c.error : Theme.c.on_surface_dim
                }
            }

            SystemClock {
                id: clock

                precision: SystemClock.Minutes
            }
        }
    }
}
