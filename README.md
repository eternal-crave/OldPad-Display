# OldPad Display

Use an old iPad, or any other tablet or phone with a web browser, as a second monitor for **Windows 10/11** or **macOS**. It even works on iPads stuck on iOS 9.3.5, such as the iPad mini 1. It's free and open source ([MIT](LICENSE)), and there's nothing to install on the device: it runs in the browser, with no app, jailbreak or sideloading.

**Why:** the usual second-screen apps (Duet, Splashtop, spacedesk, Sidecar) are either paid, need a much newer iOS, or work on only one of Windows and macOS. Every old tablet can still open a web page, so that's what OldPad uses.

## Download

| Your computer | Download | Guide inside the zip |
|---|---|---|
| **Windows 10 / 11** | [OldPad-Display-Windows.zip](https://github.com/eternal-crave/OldPad-Display/releases/latest/download/OldPad-Display-Windows.zip) | [README-Windows.md](README-Windows.md) |
| **macOS** | [OldPad-Display-Mac.zip](https://github.com/eternal-crave/OldPad-Display/releases/latest/download/OldPad-Display-Mac.zip) | [README-Mac.md](README-Mac.md) |

Each zip has only the files that system needs and a step-by-step guide. All versions are on the [Releases page](https://github.com/eternal-crave/OldPad-Display/releases). You can also `git clone` this repository and follow the steps below.

## Requirements

**You install:**
- **Python 3.8 or newer**, free from https://www.python.org/downloads/. On a Mac, `xcode-select --install` also gives you Python 3.
- **A virtual screen (optional).** Without one, the tablet mirrors your main screen instead of being a second monitor.
  - Windows: [SudoVDA](https://github.com/SudoMaker/SudoVDA), which comes with Apollo and is used automatically, or the free [Virtual Display Driver](https://github.com/VirtualDrivers/Virtual-Display-Driver).
  - Mac: the free tier of [BetterDisplay](https://github.com/waydabber/BetterDisplay), or [DeskPad](https://github.com/Stengo/DeskPad).

**Installed automatically** the first time you start it (from [requirements.txt](requirements.txt), into a private `.venv` folder next to the scripts (`.venv-mac` on a Mac), so your system Python is left alone):

| Library | Used for | License |
|---|---|---|
| [mss](https://github.com/BoboTiG/python-mss) | Screen capture | MIT |
| [NumPy](https://numpy.org) | Finding the parts of the screen that changed | BSD |
| [Pillow](https://python-pillow.org) | JPEG encoding | MIT-CMU |
| [aiohttp](https://github.com/aio-libs/aiohttp) | Web server and WebSocket for the tablet | Apache-2.0 |
| [pynput](https://github.com/moses-palmer/pynput) | Turning touches into mouse clicks | LGPL-3.0 |

This first start needs an internet connection; after that it runs offline on your local network.

**On the device you use as the screen:** nothing to install, only a web browser, on the same Wi-Fi as the computer.

| Device | Browser | Status |
|---|---|---|
| iPad, iPhone or iPod touch on iOS 9 or newer | Safari | **Tested** on an iPad mini 1 with iOS 9.3.5 |
| Android tablet or phone (Android 4.4 or newer), Amazon Fire tablet | Chrome, Silk | Should work; not tested yet |
| Another computer, such as an old laptop | Any current browser | **Tested** in Chrome: picture, mouse and keyboard. |

The picture is scaled to fit any screen. For a tablet that isn't 4:3 like an iPad, make the virtual screen the same shape (for example 1280 × 800 for many Android tablets) and pick it once from the menu or with `--monitor`.

**Permissions:**
- Windows: an admin prompt (click Yes) so the tablet can get through Windows Firewall while OldPad runs. Not needed if the firewall already allows it, and `--no-firewall` skips it.
- Mac: **Screen Recording** (for the picture) and **Accessibility** (for touch) for Terminal.

## How it works, in short

```
 computer                                      tablet (browser)
 virtual screen  ->  oldpad_display.py  ==Wi-Fi==>  web page draws only
 (1024x768)          captures, sends only           the changed parts,
                     changed parts as JPEG   <==    sends touches back
                     moves/clicks the mouse         as mouse clicks
```

Nothing changing on screen means almost nothing is sent. Moving content is sent slightly blurry so it keeps up. Big moves are sent at half resolution, a quarter of the pixels for an old tablet to decode. Everything is sent sharp again as soon as it stops. The computer prepares the next update while the tablet is still drawing the current one.

## 1. Give the computer an extra (virtual) screen

Without this step the tablet just **mirrors** your main screen. That works, but it's not a second monitor.

### Windows 10 / 11

**Already have Apollo installed?** Skip this step. Apollo includes the **SudoVDA** virtual display driver, and OldPad Display uses it automatically:
- When OldPad starts, it adds a 1024 × 768 screen.
- When you close the OldPad window, it removes the screen again.
- No admin rights are needed.
- Place the screen once in **Settings → System → Display**, and Windows remembers where you put it.

Without Apollo:

1. Install the free, open-source **Virtual Display Driver** by opening PowerShell and running:
   ```powershell
   winget install --id=VirtualDrivers.Virtual-Display-Driver -e
   ```
   You can also use the installer from https://github.com/VirtualDrivers/Virtual-Display-Driver/releases.
2. Open **Settings → System → Display**. A new display appears.
   - Choose **Extend these displays**.
   - Select the new display and set **Resolution 1024 × 768** and **Scale 100 %**.
   - Drag it in the arrangement to where the tablet physically sits.
3. If 1024 × 768 is not offered:
   - Add it to `C:\VirtualDisplayDriver\vdd_settings.xml` under `<resolutions>`.
   - Then in Device Manager, under Display adapters, disable and re-enable *Virtual Display Driver*.

### macOS

1. Install **BetterDisplay** (free tier) from https://github.com/waydabber/BetterDisplay.
2. In its menu, choose **Create New Virtual Screen** with a **4:3** aspect ratio.
3. Set it to **1024 × 768**.
4. In **System Settings → Displays**, arrange it next to your main screen.

The free, open-source **DeskPad** also works.

## 2. Start OldPad Display on the computer

You need **Python 3.8 or newer** (free, see [Requirements](#requirements)).

- **Windows**
  1. Install Python from https://www.python.org/downloads/ and tick **"Add python.exe to PATH"**.
  2. Double-click **`start-windows.bat`**. The first start installs everything, which takes about a minute.
  3. Windows asks for admin permission (**click Yes**). OldPad uses it only to let the tablet through Windows Firewall while it runs:
     - Any Python block rules are switched off for that time, and one temporary rule is added: TCP port 8765, local network only, Private networks only.
     - When you close the window, everything is put back exactly as it was.
     - If OldPad gets killed (for example by a shutdown), the next start puts things back first.
     - Details are in [firewall.py](firewall.py).
- **Mac**
  1. Open Terminal in this folder and run `bash start-mac.command`. Double-clicking the file works too, after `chmod +x start-mac.command`.
  2. When asked, give Terminal **Screen Recording** permission (needed for the picture) and **Accessibility** permission (needed for touch). These are under System Settings → Privacy & Security.
  3. Restart the script after granting them.

The window shows the address to open and a 4-digit **PIN**:

```
  Screens on this computer:
   -> [1] 1024x768  Virtual Display
      [2] 1920x1080  Generic PnP Monitor  (main)

  On the iPad, open Safari and go to:
      http://192.168.1.23:8765
  PIN: 4821
```

The screen that looks like an iPad (4:3, not your main screen) is picked automatically. For another shape, pick the screen once from the menu (three-finger tap) or with `--monitor N`; it's remembered.

## 3. On the iPad (or other tablet)

1. Join the **same Wi-Fi** as the computer.
2. Open **Safari**, type the address from the window, and enter the PIN. The PIN is remembered.
3. Tap **Share → Add to Home Screen** and open **OldPad** from the home screen. That gives you full screen, with no Safari bars.
4. Recommended: **Settings → General → Auto-Lock → Never**, and keep the iPad on its charger.

**Other tablets and phones:** open the same address in the browser and enter the PIN. Turn off the screen timeout in the device's display settings. The gestures below work on any touch screen.

| On the tablet | Does on the computer |
|---|---|
| Tap | Left click (tap twice for a double-click) |
| Drag one finger | Click and drag |
| Hold one finger | Right click |
| Two fingers up/down/sideways | Scroll |
| **Three-finger tap** | Menu: choose screen, picture quality, control on/off, pointer on/off |

Rotating the tablet works too: the picture is re-fitted automatically.

**Old laptop or other computer as the screen:** open the same address in its browser. Its mouse and keyboard work as usual: click, drag, right-click, the wheel, typing in any language, and shortcuts such as Ctrl+C or Shift+click. Copy and paste use the computer's clipboard. A few shortcuts stay with the laptop itself (such as Alt+Tab, or Ctrl+W and Ctrl+T in its browser). For the menu, move the mouse to the very top edge and click **Menu**, or press **Ctrl+Alt+Shift+M**.

## Options

Pass these to `start-windows.bat` / `start-mac.command` or `oldpad_display.py`:

| Option | Meaning |
|---|---|
| `--list` | List the screens and exit |
| `--monitor 2` | Always show screen 2 |
| `--virtual-screen 768x1024` | Size of the screen added through SudoVDA (Windows; default 1024x768, use 768x1024 for portrait) |
| `--no-virtual-screen` | Don't add a screen through SudoVDA; mirror or use an existing screen |
| `--quality low\|balanced\|sharp` | Picture quality (you can also change it from the menu on the tablet) |
| `--fps 20` | Cap frames per second (default 30) |
| `--no-firewall` | Windows: don't touch the firewall (no admin prompt) |
| `--no-input` | View only: touch, mouse and keyboard do nothing |
| `--no-pin` | Don't ask for a PIN (only on a network you trust) |
| `--port 8766` | Use another port |

Settings (PIN, last screen, quality) are saved in `~/.oldpad-display.json`. Delete it to get a new PIN.

## Troubleshooting

- **The tablet can't open the page.**
  - Make sure both devices are on the same Wi-Fi, and not a guest network, which usually blocks devices from seeing each other.
  - On Windows, the network must be **Private** (Settings → Network → your connection), and you need to click Yes on OldPad's admin prompt. The window says whether the firewall was opened.
  - To undo OldPad's firewall changes by hand, run `python firewall.py --restore` in an admin terminal.
  - Try the other addresses the window prints.
- **Wrong screen shown.** Three-finger tap → pick the screen, or start with `--monitor N`.
- **Laggy.**
  - Three-finger tap → **Fast**.
  - Use 5 GHz Wi-Fi if you have it.
  - Big moving areas, like video, are the hardest work for an old tablet. Text, chat and dashboards are fine.
- **Mac: black picture.** Give Screen Recording permission to Terminal, then restart the script.
- **Mac: touches do nothing.** Give Accessibility permission to Terminal.
- **Home Screen icon stopped working.** The computer's IP address changed. Add it again, or reserve the IP in your router.

## Security

- **Local network only.** It talks to no internet service, and nothing leaves your network.
- **PIN required.** The tablet must enter the PIN shown on the computer, and wrong guesses are slowed down. It's a 4-digit PIN over plain HTTP, meant for a home network. Don't run it on public Wi-Fi.
- **Windows Firewall.** It's opened only while OldPad runs, and only for its port, from the local network, on Private networks. It's restored when OldPad closes.
- **View-only mode.** Use `--no-input` if the tablet should only show the screen and never control the mouse or keyboard.

## Tested so far

- **Windows 11 with an iPad mini 1 on iOS 9.3.5:** works, including picture, touch and the temporary firewall opening.
- **Windows 11 with SudoVDA** (driver 1.10.9, from Apollo 0.4.6):
  - The screen is added at 1024 × 768 and picked automatically.
  - It is removed when the window is closed, even after a forced kill (cleaned up at the next start).
- **Automated checks:**
  - Protocol, PIN, change detection, screen switching and rotation.
  - Touch gestures, using simulated touches in a browser.
  - Mouse control, using real mouse input in Chrome: click, right-click, drag, wheel, hover, the menu. The fake mouse events browsers send after a touch are ignored, so a tap never clicks twice.
  - Keyboard, using real key input in Chrome: letters, Enter, arrows, F-keys, Ctrl/Shift shortcuts. Simulated key events for AltGr characters, dead keys, emoji, other keyboard layouts and old browsers. The computer side was checked with a stand-in keyboard: shortcuts press their modifiers only around the key, so none can get stuck.
  - The page script parses as ES5, the JavaScript version iOS 9 Safari runs.
  - A frame-rate benchmark with a simulated slow iPad: about 22 fps while scrolling.
- **Other devices** (Android, Fire tablets, iPhones): the page uses only standard web features, but hasn't been tried on them yet. Reports are very welcome.
- **Not tested yet: macOS.** Reports from Mac users are very welcome.

## How it works (for contributors)

| File | What it does |
|---|---|
| [oldpad_display.py](oldpad_display.py) | The host: web server, screen capture (mss), change detection on a 32 px grid, JPEG patches, touch → mouse (pynput) |
| [web/index.html](web/index.html) | The page the tablet opens. **Plain ES5 only** (no `let`, arrow functions, classes or template strings), because iOS 9 Safari runs nothing newer. |
| [sudovda.py](sudovda.py) | Windows: adds and removes a virtual screen through the SudoVDA driver, if it is installed |
| [firewall.py](firewall.py) | Windows: opens the firewall only while OldPad runs, then restores it |
| [make-kits.py](make-kits.py) | Builds the release zips `dist/OldPad-Display-Windows.zip` and `dist/OldPad-Display-Mac.zip`, each with its own guide ([README-Windows.md](README-Windows.md), [README-Mac.md](README-Mac.md)) |

**Making a release:** run `python make-kits.py`, then attach both zips from `dist/` to one GitHub release (`gh release create vX.Y dist/*.zip`). Keep the zip names as they are: the download links at the top always point to the newest release's files by name.

**Protocol:** a WebSocket carries binary updates, each a list of JPEG patches. Every patch has a position and size; half-resolution JPEGs are scaled up by the page. The page acknowledges every update it has drawn, and the host keeps at most two updates in flight. Mouse pointer moves, touches and settings travel as small JSON text messages.

Issues and pull requests are welcome, especially from people with Macs, Android tablets or other old devices.

## License

MIT, see [LICENSE](LICENSE).

**Third-party software.** The Python libraries listed under [Requirements](#requirements) are installed by pip at first start and aren't included in this repository or in the release zips.

The virtual display tools it works with are separate projects with their own licenses:
- [SudoVDA](https://github.com/SudoMaker/SudoVDA), which ships with Apollo
- [Virtual Display Driver](https://github.com/VirtualDrivers/Virtual-Display-Driver)
- [BetterDisplay](https://github.com/waydabber/BetterDisplay)

iPad, Mac, macOS and Safari are trademarks of Apple Inc. This project is not affiliated with Apple.
