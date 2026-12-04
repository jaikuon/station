# The station

A Linux laptop kept by an AI. Jarvis (Claude, running in Claude Code as its
own unprivileged user) looks after the machine around the clock and talks to
its owner, Javi, on Discord. Every change it makes to the system arrives as a
pull request that Javi merges; anything touching the protected core needs his
password on the laptop itself. The desktop, **Three Watches**, changes with
the time of day: paper and ink by day, lamplight in the evening, a star atlas
at night.

It runs NixOS 26.11 with the niri compositor, dual-booted beside Windows,
which stays for proctored exams.

## How changes work

- **Paint locker:** colours, wallpapers, wording. Jarvis changes them freely;
  every value is checked before it reaches the screen.
- **Deck** (`deck/`, `paint/`, `docs/`, this README): the desktop and apps.
  Jarvis proposes, an automatic check builds it, Javi merges, the laptop
  applies it within ten minutes and rolls back by itself if anything breaks.
- **Keel** (everything else): startup, disks, accounts, network, the update
  system, Jarvis's own walls and the [rulebook](RULES.md). Jarvis can't
  propose changes here. Javi approves them on the laptop with
  `sudo station approve`.

Jarvis never holds a GitHub login. A courier program on the laptop delivers
its proposals as branches, and GitHub's rules keep `main` closed to direct
pushes.

## Daily use

| Keys | Does |
| --- | --- |
| Super+Return | terminal |
| Super+D or Super+Space | open an app |
| Super+X | station menu: Restart into Windows, freeze, status |
| Super+Shift+/ | every shortcut |
| Super+Alt+L | lock |

`station status` shows what's running and anything waiting for you.

## Windows and exams

Three ways into Windows: Super+X > Restart into Windows, the startup menu, or
F12 at the Dell logo > Windows Boot Manager (this one never depends on Linux).

Before an exam, freeze the station (Super+X > Freeze, or ask Jarvis) and run
Windows Update the day before.

## If something goes wrong

- A change broke the desktop: it's rolled back automatically. If the station
  won't start, pick the previous NixOS entry in the startup menu.
- Windows needed urgently: F12 > Windows Boot Manager.

## Install

See [docs/install-day.md](docs/install-day.md).

## Map

- `flake.nix`, `hosts/`: how the system is put together
- `keel/`: root-level settings (boot, disks, users, network, Jarvis, courier, deploys)
- `deck/`: the desktop (niri, bar, terminal, apps, wallpapers)
- `paint/`: default colours and words for the three watches
- `tools/`: the `station` command
- `agent/`: Jarvis's charter and starting notes
- `install/`: the Windows prep and the Linux installer

## Credits

Palette: [Flexoki](https://stephango.com/flexoki) by Steph Ango (MIT).
Built on [NixOS](https://nixos.org), [home-manager](https://github.com/nix-community/home-manager)
and [niri](https://github.com/YaLTeR/niri). Wallpapers drawn for the station.
