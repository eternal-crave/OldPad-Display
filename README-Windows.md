# OldPad Display for Windows

Turn an old iPad (iOS 9 or newer, for example an iPad mini 1) into a **second screen for your Windows 10/11 PC**. Other tablets, phones and even old laptops work too: anything with a web browser. It's free, and you install nothing on the device: it runs in the browser.

**You need:**
- the PC and the iPad (or other tablet) on the **same network** (the PC can be on a cable to the same router);
- **Python 3.8 or newer** on the PC;
- a **virtual display driver** for the extra screen. This is optional: without it the tablet mirrors your main screen. If **Apollo** is installed you already have one (SudoVDA).

Everything else (the Python libraries listed in `requirements.txt`) is downloaded automatically the first time you start it.

---

## 1. One-time setup on the PC

1. **Install Python 3.** Download it from https://www.python.org/downloads/ and run the installer. Tick **"Add python.exe to PATH"** on its first screen.
2. **Give the PC an extra screen.**
   - **Apollo is installed?** Skip this step. OldPad adds a 1024 × 768 screen through Apollo's SudoVDA driver when it starts and removes it when it closes.
   - **Otherwise,** install the free **Virtual Display Driver**:
     1. Open PowerShell and run `winget install --id=VirtualDrivers.Virtual-Display-Driver -e`, or use the installer from https://github.com/VirtualDrivers/Virtual-Display-Driver/releases.
     2. Open **Settings → System → Display**, choose **Extend these displays**, select the new display and set **1024 × 768** with **Scale 100 %**.
   - Either way, drag the new screen in **Settings → System → Display** to where the iPad sits. Windows remembers it.
3. **Unzip this kit:** right-click the zip → **Extract All**, for example into Documents. Don't start it from inside the zip.

## 2. Start it

1. Double-click **`start-windows.bat`**.
   - If Windows warns that the file came from the internet, click **More info → Run anyway** (or **Run**).
   - The first start downloads what it needs. That takes about a minute and only happens once.
2. If Windows asks for **admin permission**, click **Yes**. OldPad uses it only to let the iPad through Windows Firewall while it runs:
   - one temporary rule for its port, local network only, Private networks only;
   - any rules that block Python are switched off for that time;
   - when you close the window, everything is put back exactly as it was. After a crash or power cut, the next start puts it back first.
   - If you click No, OldPad still runs, but the iPad may not be able to connect.
3. The window now shows the address to open and a 4-digit **PIN**, like this:
   ```
   On the iPad, open Safari and go to:
       http://192.168.1.23:8765
   PIN: 4821
   ```

To **stop**, close the window.

## 3. On the iPad (or other tablet)

1. Join the **same Wi-Fi** as the PC.
2. Open **Safari**, type the address shown in the window, and enter the **PIN**.
3. Tap **Share → Add to Home Screen**, then open **OldPad** from the home screen. It opens full screen, and you enter the PIN once more there.
4. Recommended: **Settings → General → Auto-Lock → Never**, and keep the iPad charging. A USB cable is fine for charging, but the picture always goes over Wi-Fi.

**Other tablets and phones:** open the same address in the browser and enter the PIN. Turn off the screen timeout in the device's display settings. If the tablet isn't 4:3 like an iPad, make the extra screen the same shape (for example 1280 × 800) and pick it once with a three-finger tap.

**Old laptop or other computer as the screen:** open the same address in its browser. Its mouse and keyboard work as usual: click, drag, right-click, the wheel, typing in any language, and shortcuts such as Ctrl+C or Shift+click. Copy and paste use the computer's clipboard. A few shortcuts stay with the laptop itself (such as Alt+Tab, or Ctrl+W and Ctrl+T in its browser). For the menu, move the mouse to the very top edge and click **Menu**, or press **Ctrl+Alt+Shift+M**.

| On the tablet | Does on the PC |
|---|---|
| Tap | Click (tap twice for a double-click) |
| Drag one finger | Click and drag |
| Hold one finger | Right-click |
| Two fingers | Scroll |
| **Three-finger tap** | Menu: choose screen, picture quality (Fast / Balanced / Sharp), control on/off, pointer on/off |

Moving things are sent a little blurry so they stay smooth, and they turn sharp as soon as they stop.

## Problems?

| Problem | Fix |
|---|---|
| "Python 3 is not installed" | Install it from python.org with **Add python.exe to PATH** ticked, then start again. |
| Tablet can't open the page | Same Wi-Fi, not a guest network. The PC's network must be **Private**: Settings → Network & internet → your connection. Click **Yes** on OldPad's admin prompt. Try the other addresses the window shows. |
| Tablet shows the main screen, not an extra one | Install a virtual display driver (step 1.2), or three-finger tap → pick the screen. |
| "Port 8765 is busy" | OldPad is already running in another window. Close it first. |
| Laggy | Three-finger tap → **Fast**. 5 GHz Wi-Fi helps. |
| Home Screen icon stopped working | The PC's address changed. Add it to the Home Screen again, or reserve the address in your router. |
| Forgot the PIN | It's shown every time OldPad starts. |

Useful options go after the file name when you start it from a Command Prompt in this folder, for example `start-windows.bat --monitor 2`:

| Option | Meaning |
|---|---|
| `--list` | Show the PC's screens and their numbers |
| `--monitor 2` | Always show screen 2 |
| `--virtual-screen 768x1024` | Size of the extra screen, e.g. portrait, or 1280x800 for many Android tablets (Apollo/SudoVDA only; default 1024x768) |
| `--no-virtual-screen` | Don't add an extra screen through SudoVDA |
| `--quality low` | Start in Fast mode (`balanced`, `sharp` also work) |
| `--no-firewall` | Don't touch Windows Firewall (no admin prompt) |
| `--no-input` | View only: touch, mouse and keyboard do nothing |

---

OldPad Display is free and open source under the MIT License (see `LICENSE`). Source code, updates and issues: https://github.com/eternal-crave/OldPad-Display

*Tested on Windows 11 with an iPad mini 1 on iOS 9.3.5.*
