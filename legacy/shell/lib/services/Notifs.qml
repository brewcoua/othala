pragma Singleton

// The notification daemon.
//
// astral owns org.freedesktop.Notifications while it runs, which is why
// `othala shell use astral` does not also start mako: two daemons cannot both
// hold that name, and the second one to ask simply never receives anything.
//
// Two lists come out of it. `history` is everything still tracked, shown in
// the centre until dismissed. `popups` is the short-lived subset drawn as
// toasts; a notification leaves `popups` when its timeout expires but stays
// in `history`, which is the distinction a notification area exists for.
// The centre shows `history` as `groups`, one per application. `unread` is
// what arrived since the centre was last open, which the bar's bell shows.

import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Services.Notifications
import qs.lib

Singleton {
    id: root

    readonly property var history: server.trackedNotifications
    readonly property int count: root.history.values.length

    // Do not disturb: notifications are still kept, but only critical ones
    // pop up. It survives a restart, in the shell's own state file.
    property alias dnd: state.dnd

    // Mutes an application's toasts, or lifts it.
    function setMuted(app: string, muted: bool): void {
        const rest = Settings.notifications.muted.filter(name => name !== app);
        Settings.notifications.muted = muted ? rest.concat([app]) : rest;
    }

    // One entry per application, most recently heard from first:
    // { app, icon, notifications (newest first) }.
    readonly property var groups: {
        const byApp = new Map();
        const all = root.history.values;
        for (let i = all.length - 1; i >= 0; i--) {
            const n = all[i];
            const app = n.appName || "Unknown";
            if (!byApp.has(app))
                byApp.set(app, {
                    "app": app,
                    "icon": root.icon(n),
                    "notifications": []
                });
            byApp.get(app).notifications.push(n);
        }
        return Array.from(byApp.values());
    }

    // The sender's icon, else its application's: most senders, browsers
    // among them, leave app_icon empty and name their desktop entry instead.
    function icon(notification: var): string {
        return notification.appIcon || DesktopEntries.heuristicLookup(notification.desktopEntry || notification.appName)?.icon || "";
    }

    // When each notification arrived, by id: the specification carries no
    // timestamp. One restored across a reload counts from the reload.
    property var arrived: ({})

    SystemClock {
        id: clock

        precision: SystemClock.Minutes
    }

    // How long ago a notification arrived, as the centre and toasts label it.
    function age(id: int): string {
        const minutes = Math.floor((clock.date - (root.arrived[id] ?? clock.date)) / 60000);
        if (minutes < 1)
            return "now";
        if (minutes < 60)
            return minutes + "m";
        if (minutes < 24 * 60)
            return Math.floor(minutes / 60) + "h";
        return Math.floor(minutes / (24 * 60)) + "d";
    }

    // Ids that arrived while the centre was shut, since it was last open.
    // Those restored across a reload were there before it, so count as seen.
    property var unseen: []
    readonly property var unread: root.history.values.filter(n => root.unseen.includes(n.id))
    // The highest NotificationUrgency among them, -1 for none.
    readonly property int unreadUrgency: root.unread.reduce((most, n) => Math.max(most, n.urgency), -1)

    Connections {
        target: Ui

        function onCentreChanged(): void {
            if (Ui.centre)
                root.unseen = [];
        }
    }

    property var popups: []
    readonly property bool hasPopups: root.popups.length > 0

    // Most recent first, and never more than this many at once: a burst from
    // a misbehaving application must not paper over the screen.
    readonly property int maxPopups: Settings.notifications.maxPopups

    // Seconds a toast stays up when the sender does not say. The
    // specification leaves this to the server, and critical notifications are
    // conventionally left for the user to dismiss. Low urgency keeps the
    // original 4:7 ratio to normal.
    function timeout(notification: var): real {
        if (notification.expireTimeout === 0)
            return 0;
        if (notification.expireTimeout > 0)
            return notification.expireTimeout;
        if (notification.urgency === NotificationUrgency.Critical)
            return 0;
        const normal = Settings.notifications.timeout / 1000;
        return notification.urgency === NotificationUrgency.Low ? normal * 4 / 7 : normal;
    }

    function dismissPopup(notification: var): void {
        root.popups = root.popups.filter(item => item !== notification);
    }

    function dismiss(notification: var): void {
        root.dismissPopup(notification);
        notification.dismiss();
    }

    function dismissApp(app: string): void {
        for (const notification of root.history.values.slice()) {
            if ((notification.appName || "Unknown") === app)
                root.dismiss(notification);
        }
    }

    function clear(): void {
        for (const notification of root.history.values.slice())
            notification.dismiss();
        root.popups = [];
    }

    NotificationServer {
        id: server

        // Kept across a shell reload so an unattended machine does not lose
        // what arrived while the QML was being edited.
        keepOnReload: true

        actionsSupported: true
        actionIconsSupported: true
        bodySupported: true
        bodyMarkupSupported: true
        imageSupported: true
        persistenceSupported: true

        onNotification: notification => {
            notification.tracked = true;
            root.arrived[notification.id] = Date.now();

            if (notification.lastGeneration)
                return;
            if (!Ui.centre)
                root.unseen = root.unseen.concat([notification.id]);
            if (root.dnd && notification.urgency !== NotificationUrgency.Critical)
                return;
            if (Settings.notifications.muted.includes(notification.appName || "Unknown"))
                return;

            root.popups = [notification].concat(root.popups).slice(0, root.maxPopups);

            notification.closed.connect(() => root.dismissPopup(notification));
        }
    }

    StateFile {
        name: "astral"

        JsonAdapter {
            id: state

            property bool dnd: false
        }
    }
}
