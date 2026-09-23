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

            Rectangle {
                id: card

                anchors.centerIn: parent
                width: Math.min(Math.round(parent.width / 3), 420)
                height: column.implicitHeight + 4 * Look.pad

                color: Look.fade(Look.c.surface, Look.alpha)
                radius: Look.radius
                border.width: Look.border
                border.color: scope.failed ? Look.c.error : Look.c.border

                Behavior on border.color {
                    ColorAnimation {
                        duration: 160
                    }
                }

                Column {
                    id: column

                    anchors.centerIn: parent
                    width: parent.width - 4 * Look.pad
                    spacing: Look.pad

                    Glyph {
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: Icons.lock
                        color: scope.failed ? Look.c.error : Look.c.primary
                        font.pixelSize: Math.round(Look.fontSize * 2.4)
                    }

                    StyledText {
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: Qt.formatDateTime(clock.date, "HH:mm")
                        font.pixelSize: Math.round(Look.fontSize * 2.8)
                        font.bold: true
                    }

                    StyledText {
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: Qt.formatDateTime(clock.date, "dddd d MMMM")
                        color: Look.c.on_surface_dim
                    }

                    Rectangle {
                        width: parent.width
                        height: Math.round(Look.fontSize * 2.4)
                        radius: Look.innerRadius()
                        color: Look.c.surface_alt
                        border.width: Look.border
                        border.color: field.activeFocus ? Look.c.border_active : Look.c.border

                        TextInput {
                            id: field

                            anchors.fill: parent
                            anchors.leftMargin: Look.pad
                            anchors.rightMargin: Look.pad

                            verticalAlignment: TextInput.AlignVCenter
                            echoMode: TextInput.Password
                            passwordCharacter: "•"
                            color: Look.c.on_surface
                            selectionColor: Look.c.primary
                            selectedTextColor: Look.c.on_primary
                            font.family: Look.fontUi
                            font.pixelSize: Look.fontSize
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
            }

            SystemClock {
                id: clock

                precision: SystemClock.Minutes
            }
        }
    }
}
