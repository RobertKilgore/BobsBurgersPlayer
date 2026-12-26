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

The appliance scans the media directory at startup and creates or rebuilds the library when its contents differ. To generate it manually:

```bash
cd /opt/bobs-burgers
.venv/bin/python -m player.main /media/bobs-burgers --output /opt/bobs-burgers/data/library.json
```

## 3. Reboot

```bash
sudo reboot
```

The appliance session logs in automatically through Openbox. No desktop panel or normal XFCE desktop is shown. The systemd service runs the silent recovery supervisor, which restarts MPV whenever playback exits or fails.

PolicyKit dialogs titled `Authenticate` are kept below fullscreen windows and are not focused, so they cannot interrupt MPV playback. This only changes dialog visibility; it does not authorize or deny the requested operation.

## Optional Pico 2 button controller

The player already accepts the keyboard shortcuts sent by the Pico 2 controller. Set up CircuitPython and wire the buttons using the [controller instructions](../tools/pico2_controller/README.md). Then plug the Pico into a Chromebook USB port while the player is running. It appears as a standard USB keyboard, so no Chromebook driver, package, service, or reboot is needed.

## Startup display and timing

The installer writes kiosk kernel options to `/etc/default/grub.d/50_bobs-burgers.cfg`, which Debian's GRUB actually reads. It suppresses the Debian splash and routine status output, hides GRUB's simple-entry loading echoes, and masks Plymouth while kiosk mode is active.

Kiosk mode disables only `NetworkManager-wait-online.service`, not networking. On the Chromebook, that wait added about 4.8 seconds to the measured boot critical path. MPV also starts with cursor auto-hide so the transition does not leave a visible pointer over the blank window.

The ext4 root filesystem check still runs; its clean-summary text is no longer mirrored to the screen, but fsck's output remains in the initramfs log and failures still stop boot for repair. The framebuffer-aperture warning is a nonfatal firmware-to-i915 handoff: the Chromebook's i915 driver successfully becomes the active framebuffer afterward, and `loglevel=3` keeps that priority-3 warning off the visible console.

## Recovery behavior

- Missing media directory: the player starts and displays `NO CONTENT TO LOAD`; the last valid library is preserved until the media directory can be scanned.
- Missing, invalid, or out-of-date library: the supervisor scans the media directory and rebuilds the library before starting playback.
- Empty media directory: the player displays `NO CONTENT TO LOAD`.
- MPV crash or exit: the service restarts it after a short delay.
- Unexpected Python failure: the service restarts the player after a short delay.
- Terminal text and desktop UI are suppressed from the normal appliance path.

## Editing marker

- Press `Ctrl+Alt+R`, `q`, or `Escape` to trigger editing/recovery mode. The marker invokes the full recovery script, prevents MPV from restarting, and restores normal LightDM/desktop boot configuration.

- To leave editing/recovery mode and restart kiosk playback immediately without rebooting:

  ```bash
  sudo /usr/local/sbin/bobs-burgers-restart-kiosk
  ```

  This removes `data/editing_mode.marker`, reinstalls the kiosk LightDM and GRUB settings, enables the appliance service, and restarts LightDM.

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

- If `/opt/bobs-burgers` reports deleted tracked files, back up `data/`, then restore `origin/main` without committing deletions:

  ```bash
  sudo cp -a /opt/bobs-burgers/data /opt/bobs-burgers-data-backup
  sudo -u bobs git -C /opt/bobs-burgers fetch origin
  sudo -u bobs git -C /opt/bobs-burgers reset --hard origin/main
  sudo -u bobs git -C /opt/bobs-burgers clean -fd
  sudo -u bobs git -C /opt/bobs-burgers status
  ```
