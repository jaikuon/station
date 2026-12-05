# Install day

About two hours, mostly waiting. Keep the laptop plugged in and your phone
nearby. If anything on screen doesn't match these steps, stop and send Claude
a photo of the screen. Nothing here is a race.

Pick a day with no proctored exam in the next few days.

## Before the day (from your phone, any time)

1. **GitHub two-step login.** github.com > your picture > Settings >
   Password and authentication > enable two-factor authentication.
2. **Discord two-step login.** User Settings > My Account > Enable
   Authenticator App.
3. **Make the repo.** github.com/new > name it `station` > Public > leave
   every box unticked > Create repository. Tell Claude; Claude uploads the
   station's files into it.

## A. Windows (about 1 hour 15 minutes)

1. **Reset Windows** (recommended: it makes Windows small and quick):
   Settings > System > Recovery > Reset this PC > Remove everything >
   Local reinstall. Sign in again when it's done.
2. **Make Windows exam-ready:** install Chrome, add the Honorlock extension,
   and run Windows Update until it says you're up to date.
3. **Swap the flash drives.** Unplug the archive drive (the one with
   CoillCity and ImpoPass). Plug in the games drive.
4. **Run the prep.** Start menu > type `PowerShell` > right-click Windows
   PowerShell > Run as administrator > paste this and press Enter:

   ```
   irm https://raw.githubusercontent.com/jaikuon/station/main/install/prep.ps1 | iex
   ```

   Wait for "Prep finished". If it stops, it says why; send Claude the message.
5. **Write the installer.** In the folder that opens, double-click
   `rufus-...exe` > Device: the games drive (SanDisk) > SELECT >
   `nixos-installer.iso` > START. When it asks, pick **Write in DD Image
   mode** > OK > OK (this erases the games drive). Wait for READY, close.

## B. BIOS (5 minutes)

6. Restart. At the Dell logo, tap **F2**.
7. **Boot Configuration > Secure Boot > Enable Secure Boot: off.**
   Leave Storage on "RAID On"; Windows needs it.
8. **Power > Battery Configuration > Custom: start 50, stop 80**
   (or "Primarily AC Use"). This protects the battery under both systems.
9. Apply changes, then Exit.

## C. Install (30 to 60 minutes)

10. At the Dell logo, tap **F12** and pick the **UEFI** entry for the
    SanDisk stick.
11. NixOS starts and opens an installer window by itself. **Close it**: the
    station installs its own way.
12. Top-right corner: **connect to Wi-Fi.**
13. Open **Console** (the Activities button or the Super key, then type
    `Console`).
14. Open Firefox, go to this checklist, copy the command below, paste it into
    Console with **Ctrl+Shift+V** (plain Ctrl+V doesn't work there), and
    press Enter:

    ```
    curl -fsSL https://raw.githubusercontent.com/jaikuon/station/main/install/install.sh | sudo bash
    ```

15. It checks everything, then shows the plan: two new partitions go in the
    empty space. If Windows couldn't make room itself, the plan also shrinks
    Windows to 100 GB first (its files stay as they are). Type `YES`.
16. Wait. When asked, choose your station password (twice). This is the
    password for logging in and for approving protected changes.
17. Take the USB stick out, press Enter. The laptop restarts.

## D. First login (15 minutes)

18. The station starts. Log in as `javi` with your new password.
19. The welcome opens by itself and walks you through: your town (for
    sunrise and sunset), Tailscale, GitHub, the keeper's Claude login, the
    Discord bot (give it a placeholder name like "station"; the keeper picks
    its own name, then you rename the bot), a self-test, and signing the
    rulebook.

    In the terminal, copy with **Ctrl+Shift+C** and paste with
    **Ctrl+Shift+V**. Plain Ctrl+C stops whatever is running.

    **If the bot stays offline**, `sudo station discord-check` asks Discord
    and says in plain words what's wrong (the token, the Message Content
    switch, or the bot not being in your server).

    **If the GitHub step says the courier couldn't deliver the first watch**,
    copy this into the terminal (Super+Return opens one), then do what it
    says at the end (`sudo station approve`, then `station welcome`):

    ```
    curl -fsSL https://raw.githubusercontent.com/jaikuon/station/main/install/first-watch.sh | sudo bash
    ```

## E. Check Windows still works (5 minutes)

20. Press **Super+X** > Restart into Windows > Yes. If the installer shrank
    Windows, Windows checks its drive once on this first start; let it finish.
21. In Windows, open Chrome and run the Honorlock system check.
22. Restart. The station comes back by itself.

Done. Welcome aboard (｀・ω・´)ゞ

## Exam days

- **The day before:** freeze the station (Super+X > Freeze, or tell Jarvis),
  restart into Windows, run Windows Update, run the Honorlock check.
- **Exam day:** turn the laptop on and tap **F12** > Windows Boot Manager.
  This never depends on Linux.

## If something goes wrong

- **The station won't start after a change:** in the startup menu, pick the
  second NixOS entry (the previous version), then tell Jarvis or Claude.
- **You need Windows right now:** F12 at the Dell logo > Windows Boot Manager.
- **Windows itself is broken before an exam:** that's a Windows reinstall
  (about an hour from a USB stick made with Microsoft's Media Creation Tool),
  and nothing on Windows is lost that you need. Keep the games drive around
  for this.
