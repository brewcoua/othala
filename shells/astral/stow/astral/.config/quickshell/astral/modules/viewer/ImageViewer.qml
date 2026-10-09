// The image viewer: a picture in a window of its own, a real toplevel that
// Hyprland tiles like any other (services/Viewer.qml opens it). The window
// is made on opening and destroyed on closing, so a large picture is not
// held in memory once it is gone.
//
// It opens fitted to the window; the wheel and the toolbar's slider zoom, at
// the pointer for the wheel, a drag pans, and a double click toggles fitted
// and actual size.
// Previous and next walk the other pictures in its folder, by name.

import QtQuick
import QtQuick.Layouts
import Qt.labs.folderlistmodel
import Quickshell
import qs.lib.services
import qs.services
import qs.components
import qs.lib.components

LazyLoader {
    active: Viewer.open

    FloatingWindow {
        id: win

        // 0 is fitted; anything else, the scale it was zoomed to.
        property real zoom: 0
        // The picture's centre, from the view's. It can be dragged at any
        // zoom, until its edge reaches the middle of the view, so some of it
        // always stays in sight.
        property point offset: Qt.point(0, 0)
        readonly property bool turned: Viewer.rotation % 180 !== 0
        readonly property real naturalWidth: win.turned ? picture.item?.implicitHeight ?? 0 : picture.item?.implicitWidth ?? 0
        readonly property real naturalHeight: win.turned ? picture.item?.implicitWidth ?? 0 : picture.item?.implicitHeight ?? 0
        readonly property real fitted: win.naturalWidth > 0 && win.naturalHeight > 0 ? Math.min(view.width / win.naturalWidth, view.height / win.naturalHeight) : 1
        readonly property real shown: win.zoom > 0 ? win.zoom : win.fitted
        // The slider's range, on a log scale so each stretch of it is the same
        // factor.
        readonly property real minZoom: 0.05
        readonly property real maxZoom: 32
        // How far the properties panel is out, animated.
        property real reveal: Viewer.details ? 1 : 0

        Behavior on reveal {
            Anim {
                curve: "emphasized"
            }
        }

        // Read again once the folder has loaded, which it does after opening.
        readonly property int index: pictures.count > 0 ? pictures.indexOf("file://" + Viewer.path) : -1

        // Keeps the point under (x, y), in the view, where it is.
        function zoomTo(scale: real, x: real, y: real): void {
            const next = Math.max(win.minZoom, Math.min(win.maxZoom, scale));
            const k = next / win.shown;
            const dx = x - view.width / 2 - win.offset.x;
            const dy = y - view.height / 2 - win.offset.y;
            win.zoom = next;
            win.moveTo(x - view.width / 2 - dx * k, y - view.height / 2 - dy * k);
        }

        function zoomBy(factor: real): void {
            win.zoomTo(win.shown * factor, view.width / 2, view.height / 2);
        }

        function moveTo(x: real, y: real): void {
            const w = win.naturalWidth * win.shown / 2;
            const h = win.naturalHeight * win.shown / 2;
            win.offset = Qt.point(Math.max(-w, Math.min(w, x)), Math.max(-h, Math.min(h, y)));
        }

        function fit(): void {
            win.zoom = 0;
            win.offset = Qt.point(0, 0);
        }

        function step(delta: int): void {
            const count = pictures.count;
            if (count < 2 || win.index < 0)
                return;
            win.fit();
            Viewer.show(pictures.get((win.index + delta + count) % count, "filePath"));
        }

        // The next picture takes its place; the last one closes the window.
        function trash(): void {
            const gone = Viewer.path;
            if (pictures.count < 2)
                Viewer.close();
            else
                win.step(1);
            Viewer.trash(gone);
        }

        visible: true
        title: Viewer.name + " — Images"
        color: Theme.c.base
        implicitWidth: 1100
        implicitHeight: 750

        // Closed by the compositor rather than by the viewer's own keys.
        onVisibleChanged: {
            if (!win.visible)
                Viewer.close();
        }

        FolderListModel {
            id: pictures

            folder: "file://" + Viewer.folder
            nameFilters: Viewer.extensions.map(e => "*." + e)
            caseSensitive: false
            showDirs: false
            sortField: FolderListModel.Name
        }

        Details {
            id: details

            x: win.width - details.width * win.reveal
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            visible: win.reveal > 0
        }

        Item {
            id: view

            anchors.left: parent.left
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.right: parent.right
            anchors.rightMargin: details.width * win.reveal
            clip: true

            // Animated pictures play; the rest are read at full size once.
            Loader {
                id: picture

                anchors.centerIn: parent
                anchors.horizontalCenterOffset: win.offset.x
                anchors.verticalCenterOffset: win.offset.y
                width: (picture.item?.implicitWidth ?? 0) * win.shown
                height: (picture.item?.implicitHeight ?? 0) * win.shown
                rotation: Viewer.rotation
                sourceComponent: /\.(gif|webp)$/i.test(Viewer.path) ? animated : still
            }
        }

        // Over the view, for the drag, the wheel and the double click, all in
        // the view's coordinates.
        MouseArea {
            id: pan

            property point from
            property point start

            anchors.fill: view
            cursorShape: pan.pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
            onPressed: mouse => {
                pan.from = Qt.point(mouse.x, mouse.y);
                pan.start = win.offset;
            }
            onPositionChanged: mouse => win.moveTo(pan.start.x + mouse.x - pan.from.x, pan.start.y + mouse.y - pan.from.y)
            onWheel: wheel => win.zoomTo(win.shown * Math.pow(1.2, wheel.angleDelta.y / 120), wheel.x, wheel.y)
            onDoubleClicked: mouse => {
                if (win.zoom === 0 && win.fitted !== 1)
                    win.zoomTo(1, mouse.x, mouse.y);
                else
                    win.fit();
            }
        }

        Component {
            id: still

            Image {
                source: "file://" + Viewer.path
                asynchronous: true
                autoTransform: true
                cache: false
                smooth: true
                mipmap: true
            }
        }

        Component {
            id: animated

            AnimatedImage {
                source: "file://" + Viewer.path
                cache: false
                smooth: true
            }
        }

        StyledText {
            anchors.centerIn: view
            visible: picture.item?.status === Image.Error
            text: "Cannot open " + Viewer.name
            color: Theme.c.on_surface_dim
        }

        PinchHandler {
            id: pinch

            property real from: 1

            target: null
            onActiveChanged: {
                if (pinch.active)
                    pinch.from = win.shown;
            }
            onActiveScaleChanged: win.zoomTo(pinch.from * pinch.activeScale, pinch.centroid.position.x, pinch.centroid.position.y)
        }

        // The picture's name, its place in the folder and its size.
        Rectangle {
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.margins: Style.spacing.large
            implicitWidth: caption.implicitWidth + 2 * Style.padding.larger
            implicitHeight: caption.implicitHeight + 2 * Style.padding.small
            radius: Style.rounding.full
            color: Theme.c.surface
            border.width: Math.max(1, Theme.border)
            border.color: Theme.c.border

            StyledText {
                id: caption

                anchors.centerIn: parent
                text: [Viewer.name, pictures.count > 1 && win.index >= 0 ? (win.index + 1) + "/" + pictures.count : "", picture.item?.implicitWidth > 0 ? picture.item.implicitWidth + "×" + picture.item.implicitHeight : ""].filter(s => s !== "").join(" · ")
                font.pixelSize: Style.fontSizes.small
            }
        }

        Minimap {
            anchors.right: view.right
            anchors.top: parent.top
            anchors.margins: Style.spacing.large
            naturalWidth: win.naturalWidth
            naturalHeight: win.naturalHeight
            zoom: win.shown
            offset: win.offset
            viewport: Qt.size(view.width, view.height)
            onNavigate: (x, y) => win.moveTo(x, y)
        }

        ToolBar {
            anchors.horizontalCenter: view.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: Style.spacing.large

            ToolButton {
                icon: Icons.backward
                tip: "Previous (←)"
                enabled: pictures.count > 1
                onClicked: win.step(-1)
            }

            ToolButton {
                icon: Icons.forward
                tip: "Next (→)"
                enabled: pictures.count > 1
                onClicked: win.step(1)
            }

            ToolDivider {}

            ToolButton {
                icon: Icons.zoomOut
                tip: "Zoom out (-)"
                onClicked: win.zoomBy(1 / 1.25)
            }

            Slider {
                Layout.preferredWidth: Math.round(Theme.fontSize * 10)
                Layout.preferredHeight: Style.iconSize + 2 * Style.padding.small
                value: Math.log(win.shown / win.minZoom) / Math.log(win.maxZoom / win.minZoom)
                onMoved: v => win.zoomBy(win.minZoom * Math.pow(win.maxZoom / win.minZoom, v) / win.shown)
            }

            StyledText {
                text: Math.round(win.shown * 100) + "%"
                horizontalAlignment: Text.AlignHCenter
                font.pixelSize: Style.fontSizes.small
                Layout.preferredWidth: Style.iconSize * 2
            }

            ToolButton {
                icon: Icons.zoomIn
                tip: "Zoom in (+)"
                onClicked: win.zoomBy(1.25)
            }

            ToolButton {
                icon: Icons.fit
                tip: "Fit (F)"
                filled: win.zoom === 0
                onClicked: win.fit()
            }

            ToolDivider {}

            ToolButton {
                icon: Icons.rotate
                tip: "Rotate (R)"
                onClicked: Viewer.rotation = (Viewer.rotation + 90) % 360
            }

            ToolButton {
                icon: Icons.copy
                tip: "Copy (C)"
                onClicked: Viewer.copy()
            }

            ToolButton {
                icon: Icons.folder
                tip: "Show in folder (O)"
                onClicked: Viewer.reveal()
            }

            ToolButton {
                icon: Icons.info
                tip: "Properties (I)"
                filled: Viewer.details
                onClicked: Viewer.details = !Viewer.details
            }

            ToolButton {
                icon: Icons.trash
                tip: "Move to trash (Delete)"
                onClicked: win.trash()
            }
        }

        Item {
            focus: true

            Keys.onPressed: event => {
                const act = {
                    [Qt.Key_Left]: () => win.step(-1),
                    [Qt.Key_H]: () => win.step(-1),
                    [Qt.Key_Right]: () => win.step(1),
                    [Qt.Key_L]: () => win.step(1),
                    [Qt.Key_Plus]: () => win.zoomBy(1.25),
                    [Qt.Key_Equal]: () => win.zoomBy(1.25),
                    [Qt.Key_Minus]: () => win.zoomBy(1 / 1.25),
                    [Qt.Key_0]: () => win.zoomTo(1, view.width / 2, view.height / 2),
                    [Qt.Key_F]: () => win.fit(),
                    [Qt.Key_R]: () => Viewer.rotation = (Viewer.rotation + 90) % 360,
                    [Qt.Key_C]: () => Viewer.copy(),
                    [Qt.Key_O]: () => Viewer.reveal(),
                    [Qt.Key_I]: () => Viewer.details = !Viewer.details,
                    [Qt.Key_Delete]: () => win.trash(),
                    [Qt.Key_Escape]: () => Viewer.close(),
                    [Qt.Key_Q]: () => Viewer.close()
                }[event.key];
                if (act) {
                    act();
                    event.accepted = true;
                }
            }
        }
    }
}
