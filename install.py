#!/usr/bin/env python3
"""Install this checkout into the current user's home, without modifying other installs."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
MARKER = '.hyprwhspr-standalone'
COMMANDS = ('hyprwhspr', 'hyprwhspr-toggle', 'hyprwhspr-history-menu', 'hyprwhspr-groq-setup')


def install(home, remove=False):
    app = home / '.local/opt/hyprwhspr'
    units = Path(os.environ.get('XDG_CONFIG_HOME', home / '.config')) / 'systemd/user'
    desktop = Path(os.environ.get('XDG_DATA_HOME', home / '.local/share')) / 'applications/hyprwhspr-history.desktop'
    links = {home / '.local/bin' / name: app / 'bin' / name for name in COMMANDS}
    links.update({units / name: app / 'packaging' / name for name in ('hyprwhspr.service', 'hyprwhspr-input.service')})
    links[desktop] = app / 'packaging' / desktop.name
    if app.is_symlink() or (app.exists() and not (app / MARKER).is_file()):
        raise SystemExit(f'Unmanaged directory, keeping {app}')
    if ROOT == app or app in ROOT.parents:
        raise SystemExit('Run the installer from the source checkout.')
    for link, target in links.items():
        if link.is_symlink() and link.readlink() == target:
            continue
        if os.path.lexists(link):
            raise SystemExit(f'Existing installation detected. Refusing to replace {link}')
    if remove:
        if not (app / MARKER).is_file():
            raise SystemExit('No managed installation found.')
        for link in links:
            link.unlink(missing_ok=True)
        shutil.rmtree(app)
        return
    app.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=app.parent) as tmp:
        stage = Path(tmp) / 'app'
        stage.mkdir()
        for name in ('bin', 'config', 'lib', 'share', 'packaging'):
            shutil.copytree(ROOT / name, stage / name,
                            ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        for name in ('LICENSE', 'README.md', 'requirements.txt'):
            shutil.copy2(ROOT / name, stage / name)
        (stage / MARKER).touch()
        entry = stage / 'packaging' / desktop.name
        entry.write_text(entry.read_text().replace('Exec=hyprwhspr-history-menu',
                         f'Exec="{app}/bin/hyprwhspr-history-menu"'))
        previous = Path(tmp) / 'previous'
        if app.exists():
            app.rename(previous)
        try:
            stage.rename(app)
        except OSError:
            if previous.exists():
                previous.rename(app)
            raise
    for link, target in links.items():
        link.parent.mkdir(parents=True, exist_ok=True)
        if not link.is_symlink():
            link.symlink_to(target)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--uninstall', action='store_true')
    parser.add_argument('--files-only', action='store_true', help='Skip the systemd manager reload')
    args = parser.parse_args()
    if os.geteuid() == 0:
        parser.error('Run as your desktop user, without sudo.')
    install(Path.home(), args.uninstall)
    if not args.files_only:
        subprocess.run(['systemctl', '--user', 'daemon-reload'], check=True)
    if args.uninstall:
        print('Removed the app. Settings, credentials and history are unchanged.')
    else:
        print('Installed. Next run ~/.local/bin/hyprwhspr-groq-setup')
