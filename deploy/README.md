# Debian Appliance Deployment

This deployment target is intended for a Dell Chromebook 11 3180 running Debian XFCE with MrChromebox UEFI Full ROM.

## 1. Copy the project

On the Chromebook, copy this project to `/opt/bobs-burgers` or place it in a working copy and run:

```bash
cd /opt/bobs-burgers
sudo deploy/install_appliance.sh
```

The installer installs MPV, Openbox, LightDM, `unclutter`, Python venv support, and the appliance systemd unit.

## 2. Configure media

Place local media under `/media/bobs-burgers`. Edit `/opt/bobs-burgers/data/appliance_settings.json` if another mount path or library/state location is required.

Generate the library on that machine:

```bash
cd /opt/bobs-burgers
.venv/bin/python -m player.main /media/bobs-burgers --output /opt/bobs-burgers/data/library.json
```

## 3. Reboot

```bash
sudo reboot
```

The appliance session logs in automatically through Openbox. No desktop panel or normal XFCE desktop is shown. The systemd service runs the silent recovery supervisor, which restarts MPV whenever playback exits or fails.

## Recovery behavior

- Press **Ctrl+Alt+R** from playback or the Openbox session to run the full recovery script. **Ctrl+Alt+R**, **q**, or **Esc** works in MPV; **Ctrl+Alt+R** also works in Openbox even if MPV is missing or already closed.
- The underlying Openbox LightDM session remains available after MPV closes, so right-click the desktop or press a configured terminal shortcut to access the desktop.
- Missing media directory: the supervisor waits silently.
- Missing library: the supervisor waits silently.
- MPV crash or exit: the service restarts it after a short delay.
- Unexpected Python failure: the service restarts the player after a short delay.
- Terminal text and desktop UI are suppressed from the normal appliance path.

## Testing before reboot

```bash
sudo systemctl status bobs-burgers.service
sudo journalctl -u bobs-burgers.service -f
```

For a manual foreground test:

```bash
cd /opt/bobs-burgers
DISPLAY=:0 .venv/bin/python -m player.appliance_supervisor
```

Do not use desktop notifications or a normal Python terminal as the final appliance UI.
