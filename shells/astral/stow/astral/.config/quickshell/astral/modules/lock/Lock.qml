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
import qs.services
import qs.components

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

            color: Look.c.base

            // The look's wallpaper, dimmed. Locking should not look like a
            // different machine.
            Image {
                anchors.fill: parent
                visible: Look.wallpaper !== ""
                source: Look.wallpaper === "" ? "" : ("file://" + Look.wallpaper)
                fillMode: Image.PreserveAspectCrop
                asynchronous: true
                cache: false
            }

            Rectangle {
                anchors.fill: parent
                color: Look.fade(Look.c.base, 0.65)
            }

            Column {
                id: column

                anchors.centerIn: parent
                width: Math.min(Math.round(parent.width / 3), Math.round(Look.fontSize * 28))
                spacing: Look.spacing.normal

                StyledText {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: Qt.formatDateTime(clock.date, "HH:mm")
                    font.pixelSize: Math.round(Look.fontSize * 7)
                    font.weight: Font.Light
                }

                StyledText {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: Qt.formatDateTime(clock.date, "dddd d MMMM")
                    color: Look.c.on_surface_dim
                    font.pixelSize: Look.fontSizes.large
                }

                Item {
                    width: 1
                    height: Look.spacing.large
                }

                Rectangle {
                    id: pill

                    width: parent.width
                    height: Look.iconSize + 2 * Look.padding.larger
                    radius: Look.rounding.full
                    color: Look.fade(Look.c.surface, Look.alpha)
                    border.width: scope.failed ? Math.max(2, Look.border) : 0
                    border.color: Look.c.error

                    Glyph {
                        id: padlock

                        anchors.left: parent.left
                        anchors.leftMargin: Look.padding.larger
                        anchors.verticalCenter: parent.verticalCenter
                        text: Icons.lock
                        fill: scope.busy ? 1 : 0
                        color: scope.failed ? Look.c.error : Look.c.primary
                    }

                    TextInput {
                        id: field

                        anchors.left: padlock.right
                        anchors.leftMargin: Look.spacing.small
                        anchors.right: parent.right
                        anchors.rightMargin: Look.padding.larger
                        anchors.verticalCenter: parent.verticalCenter

                        echoMode: TextInput.Password
                        passwordCharacter: "•"
                        color: Look.c.on_surface
                        selectionColor: Look.c.primary
                        selectedTextColor: Look.c.on_primary
                        font.family: Look.fontUi
                        font.pixelSize: Look.fontSizes.larger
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
                            color: Look.c.on_surface_dim
                            font.pixelSize: field.font.pixelSize
                        }
                    }
                }

                StyledText {
                    id: message

                    anchors.horizontalCenter: parent.horizontalCenter
                    visible: message.text.length > 0
                    text: scope.status
                    color: scope.failed ? Look.c.error : Look.c.on_surface_dim
                }
            }

            SystemClock {
                id: clock

                precision: SystemClock.Minutes
            }
        }
    }
}
