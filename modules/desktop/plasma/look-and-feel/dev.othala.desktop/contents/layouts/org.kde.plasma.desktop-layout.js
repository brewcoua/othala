// Panel.screen is left unset: a new Panel lands on the primary screen, as in Breeze's panel template.
var p = new Panel;
p.location = "top";
p.height = 32;
p.floating = true;
p.addWidget("org.kde.plasma.kickoff");
// Numbers, one screen per cell: KWin's desktops span every screen, which made each cell as wide
// as both together.
var pager = p.addWidget("org.kde.plasma.pager");
pager.currentConfigGroup = ["General"];
pager.writeConfig("displayedText", "Number");
pager.writeConfig("showOnlyCurrentScreen", true);
p.addWidget("org.kde.plasma.icontasks");
p.addWidget("org.kde.plasma.marginsseparator");
p.addWidget("org.kde.plasma.systemtray");
p.addWidget("org.kde.plasma.digitalclock");

// --resetLayout drops every containment; Breeze sets the wallpaper plugin on each desktop like this.
var desktops = desktopsForActivity(currentActivity());
for (var i = 0; i < desktops.length; ++i) {
    desktops[i].wallpaperPlugin = "org.kde.image";
}
