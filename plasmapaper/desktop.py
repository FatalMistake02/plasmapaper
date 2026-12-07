import os
from pathlib import Path
from .core import atomic_write


def desktop_quote(value):
    return '"' + str(value).replace('\\', '\\\\').replace('"', '\\"').replace('`', '\\`').replace('$', '\\$').replace('%', '%%') + '"'


def sync_desktop(store, state):
    if getattr(store,"once",False):
        return
    from .profile_previews import publish
    publish(store,state)
    launcher = Path.home() / ".local/bin/plasmapaper"
    if not launcher.exists():
        return  # Running from source does not install launchers into the system.
    command = desktop_quote(launcher)
    config = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    autostart = config / "autostart/plasmapaper.desktop"
    if state["login"]:
        atomic_write(autostart, ("[Desktop Entry]\nType=Application\nName=PlasmaPaper Restore\n"
            "Comment=Restore the last wallpaper profile, then exit\nOnlyShowIn=KDE;\n"
            "X-KDE-autostart-phase=2\nExec=" + command + " --restore-login\nTerminal=false\n").encode())
    else:
        autostart.unlink(missing_ok=True)
    actions = []
    sections = []
    for profile in state["profiles"]:
        key = "Profile" + profile["id"].replace("-", "")
        actions.append(key)
        name = profile["name"].replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "")
        sections.append(f"\n[Desktop Action {key}]\nName={name}\nExec={command} --apply {desktop_quote(profile['id'])}\n")
    text = ("[Desktop Entry]\nType=Application\nName=PlasmaPaper\nGenericName=Wallpaper Profile Manager\n"
            "Comment=Native Plasma wallpapers, one profile at a time\nIcon=plasmapaper\n"
            f"Exec={command}\nTerminal=false\nCategories=Settings;DesktopSettings;Qt;KDE;\n"
            "StartupWMClass=plasmapaper\nActions=" + ";".join(actions) + (";" if actions else "") + "\n" + "".join(sections))
    data = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
    atomic_write(data / "applications/plasmapaper.desktop", text.encode())
