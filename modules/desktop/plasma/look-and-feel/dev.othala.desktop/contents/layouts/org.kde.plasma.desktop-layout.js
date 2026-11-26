// Panel.screen is left unset: a new Panel lands on the primary screen, as in Breeze's panel template.
var p = new Panel;
p.location = "top";
p.height = 32;
p.floating = true;

// groups maps a config group to its keys: { General: { key: value } }.
function add(plugin, groups) {
    var w = p.addWidget(plugin);
    for (var group in groups) {
        w.currentConfigGroup = [group];
        for (var key in groups[group]) {
            w.writeConfig(key, groups[group][key]);
        }
    }
}

add("org.kde.plasma.kickoff");
add("org.kde.plasma.marginsseparator");
add("org.kde.plasma.systemtray", { General: { reverseIconOrder: true, scaleIconsToFit: true } });
add("org.kde.plasma.marginsseparator");
add("org.kde.plasma.icontasks");
add("org.kde.plasma.panelspacer");
add("org.kde.plasma.digitalclock", { Appearance: { enabledCalendarPlugins: "holidaysevents" } });
add("org.kde.plasma.panelspacer");
// Numbers, one screen per cell: KWin's desktops span every screen, which made each cell as wide
// as both together.
add("org.kde.plasma.pager", { General: { displayedText: "Number", showOnlyCurrentScreen: true } });
add("org.kde.plasma.marginsseparator");
add("org.kde.plasma.marginsseparator");
// Shut down in place of the stock logout screen button.
add("org.kde.plasma.lock_logout", {
    General: {
        actionsOrder: "lockScreen,switchUser,requestShutDown,requestReboot,requestLogout,requestLogoutScreen,suspendToRam,suspendToDisk",
        show_requestLogoutScreen: false,
        show_requestShutDown: true
    }
});

// --resetLayout drops every containment; Breeze sets the wallpaper plugin on each desktop like this.
var desktops = desktopsForActivity(currentActivity());
for (var i = 0; i < desktops.length; ++i) {
    desktops[i].wallpaperPlugin = "org.kde.image";
}
