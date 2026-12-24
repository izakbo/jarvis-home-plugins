# Home plugins for JARVIS

Three small drop-in plugins for the voice assistant **MARK 60 — JARVIS** by [FatihMakes](https://github.com/FatihMakes).

> **Unofficial.** JARVIS is made by FatihMakes and has its own licence (CC BY-NC 4.0, no commercial use). This repository contains none of its code: only these three plugins, written for my own home. You need your own copy of JARVIS.

| Plugin | What you can say |
|---|---|
| `ha_assist.py` | "Turn on the kitchen lights", "close the blinds", "is the AC on?" |
| `ha_tv.py` | "TV volume 20", "mute the TV", "turn the TV off" |
| `mac_remote.py` | "Open Safari on the Mac", "next song on the Mac", "show me the Mac screen" |

## Install
1. Copy the plugins you want into the `plugins/` folder of JARVIS.
2. Create the folder `.jarvis-home` in your user folder.
3. Copy `config.example.json` there as `config.json` and put your own values.
4. For Home Assistant: create a separate user **without administrator rights**, log in as that user, then profile > Security > *Long-lived access tokens*. Save the token with Notepad in `.jarvis-home\token.txt`.
5. Restart JARVIS.

`HA_URL` and `HA_TOKEN` can also be set as environment variables. They win over the files.

### For the Mac
1. On the Mac: System Settings > General > Sharing > **Remote Login** on.
2. On the Windows computer, in PowerShell (press Enter twice for an empty passphrase; replace `USER` and `MAC.local`):
   ```powershell
   mkdir "$HOME\.ssh" -Force
   ssh-keygen -t ed25519 -f "$HOME\.ssh\jarvis_mac"
   type "$HOME\.ssh\jarvis_mac.pub" | ssh USER@MAC.local "mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys"
   ```
3. The first time, macOS asks on the Mac's screen to allow control of apps. *Show me the Mac screen* also needs the Screen Recording permission.

## Safety
- **Locks and doors:** `ha_assist` refuses orders about locks, doors, gates, garages and alarms in English and French. Only a plain question passes, such as "is the gate open?". It is a word filter, not a guarantee, **it does nothing in other languages**, and it cannot know a lock or a gate that has a brand or room name ("open the Nuki"). The real protection is yours: in Home Assistant, Settings > Voice assistants > *Expose*, leave them out.
- **Token:** a Home Assistant token gives the same rights as its user, so do not use your own account. Never publish `token.txt`.
- **SSH key:** anyone who has the key file can log in to the Mac. Keep it on your computer only.
- **Mac screen:** the last picture stays in the temporary folder of the computer until the next one replaces it.
- `mac_remote` cannot restart or shut down the Mac. "Lock" turns the screen off: it only locks if the Mac asks for a password at once after that.

## Tests
```
pip install requests
python tests/test_plugins.py
```
17 tests with a fake Home Assistant and a fake `ssh`. They touch nothing real.

Also checked on Windows 10 with JARVIS MARK 60 and Home Assistant 2026.12: the three plugins load, `ha_assist` gets real answers to questions, and `ha_tv` reads a real volume. In this cleaned version, orders and the Mac plugin were only tested with the fake server and the fake `ssh`.

## Français
Trois petits modules à ajouter à **MARK 60 — JARVIS** de FatihMakes : la maison (Home Assistant), le volume de la télé et le Mac. Projet non officiel, sans aucun code de JARVIS : il faut ta propre copie. Copie les fichiers dans `plugins/`, mets tes réglages dans `.jarvis-home/config.json`, puis relance JARVIS. Ne publie jamais ton jeton, et n'expose pas ta serrure à Assist.

## Licence
MIT for the files of this repository. JARVIS itself stays under its own licence. Built with the help of Claude Code.
