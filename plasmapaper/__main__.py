import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys
import time
import tempfile
from .core import Store, monitor_match


def select(state, query):
    matches = [p for p in state["profiles"] if p["id"] == query or p["name"] == query]
    if len(matches) != 1:
        raise ValueError("Profile name is missing or ambiguous. Use --list and apply its ID.")
    return matches[0]


def main(argv=None):
    parser = argparse.ArgumentParser(description="PlasmaPaper — native KDE Plasma 6 wallpaper profiles")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--export-previews",action="store_true",help="Export saved profile card thumbnails and print their folder")
    group.add_argument("--list", action="store_true", help="List saved profiles without opening the GUI")
    group.add_argument("--apply", metavar="PROFILE", help="Apply a saved profile by name or ID, then exit")
    group.add_argument("--next", action="store_true", help="Apply the next profile, then exit")
    group.add_argument("--restore-login", action="store_true", help="Wait briefly for Plasma, restore the last profile, then exit")
    group.add_argument("--restore-original", action="store_true", help="Restore the desktop backup from before the first apply")
    group.add_argument("--diagnose", action="store_true", help="Print display identity and current native settings")
    parser.add_argument('--once',action='store_true',help='Set wallpapers without installing or saving profiles')
    args = parser.parse_args(argv)
    once=args.once
    session=tempfile.TemporaryDirectory(prefix='plasmapaper-') if once else None
    store = Store(Path(session.name)/'session' if session else None)
    if once:
        store.once=True
        store.wallpaper_root=Path(os.environ.get('XDG_DATA_HOME',Path.home()/'.local/share'))/'wallpapers/PlasmaPaper'
        os.environ['PLASMAPAPER_PREVIEW_CACHE']=str(Path(session.name)/'previews')
    try:
        state = store.load()
        if args.list:
            for profile in state["profiles"]:
                print(("* " if profile["id"] == state["active"] else "  ") + profile["id"] + "  " + profile["name"])
            return 0
        if args.restore_login and (not state["login"] or not state["active"]):
            return 0
        if args.restore_login:
            logroot = Path(os.environ.get("XDG_STATE_HOME",Path.home() / ".local/state")) / "plasmapaper"
            logroot.mkdir(parents=True,exist_ok=True)
            handler = RotatingFileHandler(logroot / "login.log",maxBytes=100_000,backupCount=1)
            logging.basicConfig(handlers=[handler],level=logging.INFO,format="%(asctime)s %(message)s")
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QApplication
        QApplication.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeMenuBar, False)
        app = QApplication([sys.argv[0]])
        app.setApplicationName("plasmapaper")
        app.setDesktopFileName("plasmapaper")
        app.setQuitOnLastWindowClosed(True)
        app.commitDataRequest.connect(lambda manager: manager.setRestartHint(manager.RestartHint.RestartNever))
        from . import plasma
        from .desktop import sync_desktop
        if args.export_previews:
            from .profile_previews import rebuild
            with store.locked():
                print(rebuild(store,store.load()))
            return 0
        if args.diagnose:
            live = plasma.monitors()
            print(json.dumps({"monitors":live,"plasma":plasma.snapshot(live)},indent=2))
            return 0
        if args.apply or args.next or args.restore_login or args.restore_original:
            profile = None
            if args.apply:
                profile = select(state,args.apply)
            elif args.restore_login:
                profile = select(state,state["active"])
                deadline = time.monotonic() + 40
                previous, stable_since = None, time.monotonic()
                while True:
                    app.processEvents()
                    live = plasma.monitors()
                    signature = json.dumps(live,sort_keys=True)
                    if signature != previous:
                        previous,stable_since = signature,time.monotonic()
                    try:
                        snap = plasma.snapshot(live)
                        matches,missing = monitor_match(profile["entries"],live)
                        ready = {e["connector"] for e in snap["entries"]}
                        if matches and all(m["connector"] in ready for _,m in matches) and time.monotonic()-stable_since >= 3 and (not missing or time.monotonic() >= deadline-20):
                            break
                    except RuntimeError:
                        pass
                    if time.monotonic() >= deadline:
                        raise RuntimeError("Plasma displays did not become ready during login.")
                    time.sleep(0.5)
            elif args.next:
                profiles = state["profiles"]
                if not profiles:
                    raise ValueError("No profiles saved yet.")
                index = next((i for i,p in enumerate(profiles) if p["id"] == state["active"]), -1)
                profile = profiles[(index+1)%len(profiles)]
            live = plasma.monitors()
            with store.locked():
                if store.load()["revision"] != state["revision"]:
                    raise RuntimeError("Profiles changed during this command. Try again.")
                applied,missing = plasma.restore_original(store,state,live) if args.restore_original else plasma.apply_profile(store,state,profile,live)
                sync_desktop(store,state)
            message = f"Applied to {len(applied)} displays." + (" Missing or ambiguous: " + ", ".join(missing) if missing else "")
            print(message)
            logging.info(message)
            return 0
        from .gui import Window
        window = Window(store,once=once)
        window.show()
        return app.exec()
    except Exception as exc:
        print("PlasmaPaper: " + str(exc),file=sys.stderr)
        if args.restore_login:
            logging.exception("Login restore failed")
        return 1
    finally:
        if session:
            session.cleanup()
            os.environ.pop('PLASMAPAPER_PREVIEW_CACHE',None)


if __name__ == "__main__":
    raise SystemExit(main())
