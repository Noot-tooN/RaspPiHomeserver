# RaspPiHomeserver

NixOS configuration for a **Raspberry Pi 4 Model B, 2 GB**, with a **Raspberry Pi DAC Pro** HAT. It provides Spotify Connect and a hidden YouTube TV browser receiver, both named **RaspPi**, and uses Comin to update from this repository's `master` branch.

This is a migration from an audited Raspberry Pi OS installation. Software builds and hardware acceptance are different: see [validation status](docs/validation.md) before installing. Prepare a spare SD card and keep the existing card as the recovery path.

## What is configured

- A matched Pi kernel/firmware bundle from [nixos-raspberrypi](https://github.com/nvmd/nixos-raspberrypi), pinned in `flake.lock`, with its binary cache.
- The `rpi-dacpro` firmware overlay and the audited DAC mixer state, including de-emphasis.
- PipeWire and WirePlumber in the persistent `pita` user session. Both receivers use the shared ten-band `rasppi-eq` equalizer before the physical `rasppi-dac` output; WirePlumber restores the last-used software volume and mute state. Its standard 40% fallback applies only when no saved device-route volume exists.
- Librespot with PulseAudio output, normalization enabled, audio/credential caching disabled, and a fixed discovery port.
- Brave under Xvfb, with the existing TV user agent, a persistent profile, the verified receiver-name hook, and recovery from an empty/crashed page.
- SSH using the existing public key in `keys/pita.pub`; password login is disabled. `pita` has passwordless sudo for key-based administration. No password is embedded in the image.
- Wi-Fi provisioning after flashing, or Ethernet DHCP. Credentials never enter Git or the Nix store.
- Comin automatically follows `https://github.com/Noot-tooN/RaspPiHomeserver.git`, branch `master`, configuration `rasppi`.
- A small Go control panel for DAC volume/mute and Spotify/YouTube service status and restart, accessible over the local network and Tailscale.
- Tailscale matches HomeServer's network-only setup: normal SSH keys, Tailscale SSH disabled, client routing support, and a trusted `tailscale0` interface. LAN SSH remains available for first boot and recovery.

Mopidy/Iris, Xpra, a desktop login, and the separate standalone PulseAudio daemon are intentionally omitted. [Migration decisions](docs/migration.md) describe the differences from the old installation.

## Build

Use Nix with flakes on an **aarch64-linux** builder. An ARM Linux VM/container on an Apple Silicon Mac also works. macOS itself cannot directly execute Linux build steps. Cross-compilation produces different derivations and can lose the expected cache hits.

```sh
python3 scripts/check_cache.py
nix --accept-flake-config flake check --print-build-logs
nix --accept-flake-config build .#system
nix --accept-flake-config build .#sd-image --out-link result-image
```

The first cache-check invocation may need `accept-flake-config = true` in your Nix configuration, or explicit trust of the cache declared in `flake.nix`. The script itself passes `--accept-flake-config` when evaluating the flake.

The image is under `result-image/sd-image/*.img.zst`. Decompress it with `zstd -d`, then flash the resulting `.img` to a **spare** SD card using an imaging tool. A normal Comin update rebuilds the system generation, not the SD image.

SD images are bootstrap/recovery artifacts. Build one manually on an **aarch64-linux** PC or Linux VM when preparing a card:

```sh
nix --accept-flake-config build .#sd-image --out-link result-image
zstd -t result-image/sd-image/*.img.zst
```

Keep the verified image outside Git. Normal updates do not require another image or reflashing.

The GitHub Actions workflow runs on a native ARM64 runner and checks the cache, tests, and complete system build. It does not build or upload SD images, including on manual runs. No CI job deploys to the running Pi.

### Build times and caches

The cache check verifies the exact pinned kernel, kernel modules, firmware, Brave, PipeWire, WirePlumber, Xvfb and Tailscale outputs against `cache.nixos.org` and the Pi project's Cachix cache. It fails if a target is absent or the caches cannot be reached. It does not certify every transitive dependency.

Spotify Connect requires go-librespot 0.10.8 or newer for [mobile sign-in](https://github.com/devgianlu/go-librespot/issues/458). While nixpkgs is older, CI checks the Go compiler cache, builds 0.10.8 from source and publishes the signed receiver alongside the panel. It verifies the receiver’s runtime dependencies against the NixOS cache. Once nixpkgs catches up, the flake automatically uses and checks the upstream receiver package again.

The control panel is a small, dependency-free Go executable with embedded web assets. CI publishes its signed ARM64 output and small runtime data files to the [Nix cache release](https://github.com/Noot-tooN/RaspPiHomeserver/releases/tag/nix-cache). Comin downloads it instead of compiling Go on the Pi. The signing key lives only in the `NIX_CACHE_SIGNING_KEY` Actions secret; the Pi trusts the public key in `keys/cache.pub`. The cache has a 32 MiB uncompressed publication budget and never contains SD images or the Go toolchain. Existing content-addressed outputs are retained for rollbacks.

Only Go sources, `go.mod`, and web assets are app source inputs. Editing documentation or unrelated Nix configuration does not change the app output. Build and test flags share compiled standard-library objects within CI.

Comin is built from its pinned source. It is included in the image, so ordinary configuration changes reuse it; changing its version or dependencies can require another Go build. Generated units, scripts, initrds, and image assembly still run locally. The receiver-name change does not rebuild Brave. We avoid the Pi project's global multimedia overrides, which would cause additional rebuilds.

Weekly automation proposes input updates and merges only after the cache checks and full ARM64 build pass. A passing build is not a replacement for a boot/audio test after kernel or firmware changes.

## First boot

1. Confirm `keys/pita.pub` is a key you control before flashing. The supplied key is the existing Pi's public SSH key.
2. For Wi-Fi, mount the flashed FAT firmware partition on your computer and run:

   ```sh
   python3 scripts/prepare_wifi.py /path/to/mounted/firmware
   ```

   The helper prompts for the SSID and password without printing the password. It writes `rasppi-wifi.nmconnection` to the card, refuses to overwrite an existing file, and supports WPA-Personal networks. On boot, a root service imports the file into NetworkManager's persistent configuration and removes the boot-partition copy. The password still exists in the private NetworkManager profile; the card must be treated accordingly. No Wi-Fi file is needed for Ethernet.

3. Boot the spare card and connect with `ssh pita@rasppi.local` (or its DHCP address). The current `raspPi` SSH alias may point at the old IP; it is not changed by this repository.
4. Check the DAC and receivers using the commands below. Test at a controlled listening volume when ready.
5. Sign in/pair YouTube. The browser profile lives in `/home/pita/.config/brave-youtube-tv` and survives system updates. A fresh image requires setup again unless you separately restore that private state. Existing phone pairings may retain the old name; a fresh TV-code pairing displayed `RaspPi` in the original-system test.

For the hidden browser's first-time UI, create an SSH tunnel:

```sh
ssh -N -L 9222:127.0.0.1:9222 pita@rasppi.local
```

In a local Chromium/Brave browser, open `chrome://inspect/#devices` (or `brave://inspect/#devices`), configure `localhost:9222`, and inspect the receiver tab. DevTools' screencast lets you operate its account and pairing screens. The debugging endpoint is bound to loopback and is not opened in the firewall. Do not expose it to the LAN: it controls the logged-in browser.

Volume and mute are saved in `pita`'s WirePlumber state under
`/home/pita/.local/state/wireplumber/`. They survive normal reboots and system
updates. A fresh card without restored state starts with WirePlumber's default
volume; it cannot inherit the old card's last-used volume automatically. The
readiness service selects the DAC but does not reset its software volume or
unmute it. The audited hardware mixer settings are still restored separately.

## Tailscale enrollment

Tailscale is installed and starts on boot, but the image contains no auth key or
node identity. After the first LAN SSH login, run:

```sh
sudo tailscale up --ssh=false
```

Open the printed login URL and join the same tailnet as HomeServer. Then use
`tailscale ip -4` to obtain the Pi's address and connect with
`ssh pita@<tailscale-ip>` using your existing SSH key. With MagicDNS enabled,
`rasppi` is also available as a tailnet hostname. Tailscale SSH stays disabled;
OpenSSH provides authentication over either network.

For HomeServer-style unattended enrollment instead, provision a separate auth
key for this Pi at `/etc/tailscale/authkey` (root-owned, mode `0600`, outside Git
and the Nix store), then run `sudo systemctl start tailscaled-autoconnect`.
Without that file the enrollment service is skipped. Existing node identity is
stored under `/var/lib/tailscale` and persists across reboots and Comin updates.
Do not copy HomeServer's node state to the Pi.

The Tailscale package uses the same initial `nixpkgs-unstable` lock entry as
HomeServer, independently of the cached Pi kernel package set. It will follow
this repository's future lock updates; it does not dynamically follow
HomeServer. Like HomeServer, the firewall trusts the Tailscale interface; tailnet
access rules still govern connectivity. Unlike HomeServer, this Pi also keeps
LAN SSH open for initial setup and recovery. Client routing support does not
advertise this Pi as an exit node or subnet router.

## Control panel

Each player has an independent audio spectrum, with the Spotify song/artist and
YouTube video title. Analysis runs only while the panel is visible; audio is
never recorded or streamed to the browser.

After Tailscale enrollment, open **https://rasppi.tail0fa2e4.ts.net/** for the
Homer dashboard, matching HomeServer. The Audio link opens **/audio/** for volume,
Spotify, YouTube, and phone pairing. The Tailscale hostname redirects HTTP to HTTPS; `/audio` redirects
to `/audio/` so relative assets and API calls resolve correctly.

Caddy obtains and renews the Pi's certificate through Tailscale. The tailnet must
have HTTPS Certificates enabled in its DNS settings, as for HomeServer.
The dashboard defaults to dark mode and consists of static files served by
Caddy. The audio backend listens only on `127.0.0.1:8090`; its port is no longer
reachable from other devices. The firewall permits web access through the
trusted Tailscale interface and HTTP on the Pi's Wi-Fi (`wlan0`) and Ethernet
(`end0`) interfaces.

On the same local network, open **http://rasppi.local/** for the dashboard or
**http://rasppi.local/audio/** directly. This uses Avahi/mDNS and needs no
Tailscale enrollment or local certificate installation. `http://rasppi/audio/`
also works where the router resolves the Pi's hostname. LAN access uses HTTP;
the existing Tailscale link continues to use HTTPS.

There is no separate panel password: devices on the local network and clients
allowed by tailnet access rules can control volume and restart the two services.
The backend validates each explicitly configured public origin; arbitrary
Host, Origin, and forwarding headers do not bypass those checks.

- Choose the Spotify or YouTube tab to see its artwork and control playback.
  Press **H** for keyboard shortcuts, including Space for play/pause and arrow
  keys for skipping 15 seconds.
- In **Settings**, set the DAC's master volume from 0–100% and mute/unmute it. WirePlumber saves
  these settings as usual; opening the page does not change them.
- See Spotify and YouTube service status, with live updates every five seconds.
  A running process does not prove that casting or playback is healthy.
- Adjust Spotify and YouTube's own volumes independently of the master DAC.
  Play/pause and previous/next operate on the current session; opening the panel
  never starts playback. Spotify controls require an active Connect session.
  Paste a YouTube video link under **Open link** on the YouTube tab and choose **Play**
  to start it from your laptop without phone pairing. Regular watch links,
  `youtu.be`, Shorts, and live-video links are supported. This replaces the
  current YouTube video and starts from the beginning; playlist and timestamp
  parameters are ignored. Only the validated video ID reaches the receiver.
  YouTube previous/next require a playlist exposed by the TV player; unsupported
  controls stay disabled. A volume change does not unmute YouTube if it was muted
  in the YouTube app.
- Restart either service from **Settings**. This interrupts that app's playback; the panel reports
  that a restart was requested, then shows the actual service state.
- Select **Link a phone** on the YouTube tab to display its current TV code. On your
  phone, open YouTube → Cast → Link with TV code and enter the numbers. Opening
  pairing settings can interrupt YouTube playback. A fresh receiver is opened
  in guest mode; no Google account sign-in is required. Codes appear only on
  request and are hidden after five minutes, on refresh, or when restarting
  YouTube from the panel. Choose **Open link** to return to the link field.

The panel runs as `pita`, without sudo. It remains available when an audio or
receiver service fails, and retries startup until Tailscale has an address.
Polling is shared between viewers and stops when no page is visible.

```sh
systemctl --user status rasppi-control-panel
journalctl --user -u rasppi-control-panel -b
```

A previously built NixOS image can receive the panel through Comin after the
change reaches `master`; flashing another image is unnecessary for this addition.
See [control-panel development](apps/control-panel/README.md) for local tests
and a simulated preview that never touches the Pi.

## Updates and recovery

The system and Comin use `nixVersions.latest` from the locked package set
(currently Nix 2.35.3). Nix 2.35 evaluates flake sources without eagerly copying
the entire tree into the store. A Comin-only wrapper disables substitution for
`nix eval` and `nix derivation show`, so Nix fetches sources into its Git cache
instead of unpacking the whole source NAR onto the SD card. `nix build` retains
binary substitution. This avoids the cold nixpkgs import that blocked the SD
card with tens of thousands of small-file writes on Nix 2.34.9. Changing this
Nix package does not change the flake input pins or the Pi kernel.

Comin, the Nix daemon, and garbage collection share a background resource
budget: one CPU core, a 1,100 MiB memory ceiling,
and up to 512 MiB compressed swap. CPU priority is lowered, while disk I/O uses
normal best-effort priority. Background writeback starts at 4 MiB of dirty data,
and writers are paced at 16 MiB rather than allowing a large burst of dirty
Nixpkgs files to fill the SD card's ext4 journal. Hard disk bandwidth/IOPS limits
and the soft memory throttle are deliberately omitted: they prolonged writeback
and reclaim stalls that also blocked SSH and the players. Initial
updates can take longer. User services have 512 MiB of best-effort memory
reclaim protection to help audio and SSH remain responsive. Nix downloads
and unpacks one substitute at a time, and automatic store deduplication is off
to avoid an extra SD-card scan. Builds still use cached packages where available. Evaluation and builds each
have a 90-minute timeout so a cold cache can populate under these limits without
being repeatedly cancelled. Small updates reuse dependencies while cached.

The vendor kernel's memory controller is enabled with `cgroup_enable=memory`;
this requires a reboot when first added. Comin checks that the controller exists
before starting. The existing kernel's BFQ module prioritizes foreground SD-card
I/O; no kernel compilation is introduced. The writeback settings apply to both
SD and recovery USB boots.

To inspect the effective controls, use `systemctl show nixmaintenance.slice`
and `sysctl vm.dirty_background_bytes vm.dirty_bytes`. The maintenance slice's
`io.max` should be empty and `memory.high` should be `max`. Comin's journal records
evaluation, build, and deployment progress: `journalctl -u comin -f`.

The Pi checks `master` daily at **03:00 Europe/Belgrade**. Its local `comin-fetch.timer` triggers the fetch that starts evaluation. A merge after 03:00 waits until the following night. A Pi powered off at 03:00 waits for the next 03:00 after boot. Check the next run with `systemctl list-timers comin-fetch.timer`. To explicitly apply a pending update outside the schedule, run `sudo comin fetch`.

Before merging application changes, run `NixOS ARM64` manually on the branch and wait for its **Publish and verify the signed application cache** step. Pull-request checks do not receive the cache signing key. This makes the binary available before Comin sees the merge.

Every Sunday at 02:23 UTC (03:23 CET / 04:23 CEST), `Weekly updates` updates all flake inputs and opens a bot PR. It explicitly dispatches validation, checks expensive ARM64 cache availability, builds/tests the system, and publishes the app cache before guarded auto-merge. The merge requires an unchanged tested PR/master revision, only `flake.lock` modified, and unchanged input source identities, branches and dependency wiring. Failed builds/cache checks or broader lock changes leave the PR open for review. The repository must permit GitHub Actions to create PRs; enabling that shared create/approve setting is pending owner approval.

Nix garbage collection runs weekly and removes generations older than 30 days, preserving recent rollback options. Unlike HomeServer's policy of retaining all generations, this bounds usage on the Pi's SD card. Garbage collection shares the update resource limits.

```sh
sudo journalctl -u comin -b
systemctl --user status spotify youtube-tv rasppi-audio-ready
sudo systemctl status rasppi-dac-mixer
pactl get-default-sink
pactl list short sinks
amixer -c Pro
journalctl --user -u youtube-tv -b
```

To investigate a bad update, stop Comin before rolling back so it does not immediately reapply the same commit:

```sh
sudo systemctl stop comin
sudo nixos-rebuild switch --rollback
```

Revert/fix the Git commit and restart Comin when ready. Kernel/firmware activation needs a reboot to fully take effect. The image keeps up to five boot generations, but the original SD card is the dependable recovery path until physical rollback has been tested.

The YouTube monitor detects empty documents, browser errors and a missing name hook. It does not prove playback works or that YouTube's remote casting service is healthy. YouTube's website is fetched at runtime and can change independently of the pinned OS.

The equalizer waits for the actual PipeWire DAC output before connecting, rather
than treating a running PipeWire process as ready. Failed mixer initialization
is retried automatically. The audio recovery timer checks every 15 seconds. Once the DAC is initialized,
it restarts missing audio backends, replaces an equalizer that has been running
for 30 seconds without its output, and retries receiver starts blocked by failed
dependencies. Healthy players are left running. The DAC readiness marker survives
service stops during updates but is cleared at boot and before a new mixer
restore. This avoids waiting for the system mixer while NixOS is still activating
user services. To deliberately keep the receivers stopped for maintenance, stop
`rasppi-audio-recovery.timer` first and start it again afterward.

YouTube allows up to 60 seconds per browser command during cold startup. During
normal monitoring, a command timeout counts toward the same three consecutive
failed checks as an unhealthy page; one slow response no longer restarts the
browser. A successful check clears the failure count. Startup timeout logs name
the command, without including page or account data.

```sh
systemctl --user status rasppi-audio-recovery.timer
journalctl --user -u rasppi-audio-recovery -u youtube-tv -b
```

## SSH shell

`pita` uses Fish with HomeServer's Starship prompt, green command highlighting,
Ctrl-H word deletion, `ls`/`ll`/`lt`/`cat`/`find` abbreviations, fzf file previews,
and `!!`/`!$`/`!*` history helpers. The prompt and helpers were copied from
HomeServer revision `7b20a1d325651937afb0b9e9e338bb678a2921f5` and are managed by
NixOS. Command history and credentials are not copied. Open a new SSH session
after deployment to use the new login shell.

### Player diagnostics and notifications

The dashboard checks the actual DAC/equalizer outputs as well as service state. A player status badge opens the notification drawer with the observed failure and whether recovery is running, waiting, scheduled, disabled, or unknown. Receiver and recovery snapshots contain fixed diagnostic codes, expire when stale, and never expose raw journal output or browser/account data.

Restart acceptance is shown as pending. Success requires a different systemd invocation and a responding player with healthy audio dependencies. Blocked or slow restarts remain visible and can still complete later. The control panel tracks each restart for ten minutes.

The notification drawer separates current issues from history and orders each section by its latest update. A recovery keeps its original timestamped warning underneath it, with additional warnings expandable. Hiding a toast leaves the incident in the drawer. Recovered warnings and failed actions stay in the same tab across reloads until dismissed from history. Clear history leaves current issues visible. Routine confirmations disappear after seven seconds.
