// What a right click on a bar module or status icon opens: the item's name,
// any actions only it has (`about.extras`, each {icon, title, run}), Hide, the
// settings page it belongs to and the bar's own settings.

import QtQuick
import QtQuick.Layouts
import qs.lib
import qs.lib.services
import qs.lib.settings
import qs.lib.components
import qs.services

ColumnLayout {
    id: menu

    // {id, extras}, from Ui.popoutData; id names an entry of BarItems.
    property var about: null
    readonly property var item: BarItems.find(menu.about?.id ?? "")
    readonly property var page: Pages.find(menu.item.page)

    spacing: 0

    StyledText {
        Layout.fillWidth: true
        Layout.margins: Style.padding.small
        text: menu.item.title
        font.bold: true
        elide: Text.ElideRight
    }

    Repeater {
        model: menu.about?.extras ?? []

        ListItem {
            required property var modelData

            Layout.fillWidth: true
            icon: modelData.icon
            title: modelData.title
            onClicked: {
                modelData.run();
                Ui.closePopout();
            }
        }
    }

    ListItem {
        Layout.fillWidth: true
        icon: Icons.close
        title: "Hide " + menu.item.title
        onClicked: {
            Ui.closeAll();
            Settings.setHidden(menu.item.id, true);
        }
    }

    ListItem {
        Layout.fillWidth: true
        visible: menu.page !== undefined
        icon: menu.page?.icon ?? ""
        title: (menu.page?.title ?? "") + " settings…"
        onClicked: {
            Ui.closeAll();
            Ui.openSettings(menu.page.id);
        }
    }

    ListItem {
        Layout.fillWidth: true
        icon: Icons.settings
        title: "Bar settings…"
        onClicked: {
            Ui.closeAll();
            Ui.openSettings("bar");
        }
    }
}
