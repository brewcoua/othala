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

import QtQuick
import Quickshell
import Quickshell.Services.Notifications

Singleton {
    id: root

    readonly property var history: server.trackedNotifications
    readonly property int count: root.history.values.length

    // Do not disturb: notifications are still kept, but only critical ones
    // pop up.
    property bool dnd: false

    property var popups: []
    readonly property bool hasPopups: root.popups.length > 0

    // Most recent first, and never more than this many at once: a burst from
    // a misbehaving application must not paper over the screen.
    readonly property int maxPopups: 4

    // Seconds a toast stays up when the sender does not say. The
    // specification leaves this to the server, and critical notifications are
    // conventionally left for the user to dismiss.
    function timeout(notification: var): real {
        if (notification.expireTimeout === 0)
            return 0;
        if (notification.expireTimeout > 0)
            return notification.expireTimeout;
        if (notification.urgency === NotificationUrgency.Critical)
            return 0;
        return notification.urgency === NotificationUrgency.Low ? 4 : 7;
    }

    function dismissPopup(notification: var): void {
        root.popups = root.popups.filter(item => item !== notification);
    }

    function dismiss(notification: var): void {
        root.dismissPopup(notification);
        notification.dismiss();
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

            if (notification.lastGeneration)
                return;
            if (root.dnd && notification.urgency !== NotificationUrgency.Critical)
                return;

            root.popups = [notification].concat(root.popups).slice(0, root.maxPopups);

            notification.closed.connect(() => root.dismissPopup(notification));
        }
    }
}
