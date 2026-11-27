# OldPad Display for Mac

Turn an old iPad (iOS 9 or newer, for example an iPad mini 1) into a **second screen for your Mac**. Other tablets, phones and even old laptops work too: anything with a web browser. It's free, and you install nothing on the device: it runs in the browser.

**You need:**
- the Mac and the iPad (or other tablet) on the **same Wi-Fi**;
- **Python 3.8 or newer** on the Mac;
- the free app **BetterDisplay** for the extra screen. This is optional: without it the tablet mirrors your main screen.

Everything else (the Python libraries listed in `requirements.txt`) is downloaded automatically the first time you start it.

---

## 1. One-time setup on the Mac

1. **Install Python 3.** Download the macOS installer from https://www.python.org/downloads/ and run it.
   - Alternative: open **Terminal** and run `xcode-select --install`.
2. **Add an extra screen with BetterDisplay (free).**
   1. Download it from https://github.com/waydabber/BetterDisplay/releases, move it to Applications and open it. It lives in the menu bar.
   2. In its menu, choose **Create New Virtual Screen** (or in BetterDisplay's Settings → Displays, the **+** button).
   3. Pick the **4:3** aspect ratio and set the new screen to **1024 × 768**. Make sure it is switched on (connected).
   4. Open **System Settings → Displays**. The new screen appears there; drag it next to your main screen, where the iPad will sit.
3. **Unzip this kit** somewhere easy, for example in Documents.

## 2. Start it

1. Open **Terminal** (Applications → Utilities → Terminal).
2. Type `bash` followed by a space, **drag the file `start-mac.command`** into the Terminal window, and press **Return**.
   - The first start downloads what it needs. That takes 1–2 minutes and only happens once.
3. macOS will ask you to allow a few things for **Terminal**. Allow them all:
   - **Screen Recording**: System Settings → Privacy & Security → **Screen & System Audio Recording** → Terminal **on**. Without it the picture stays black.
   - **Accessibility**: System Settings → Privacy & Security → **Accessibility** → Terminal **on**. Without it, touch, mouse and keyboard on the tablet do nothing.
   - If asked whether Python may **accept incoming network connections**, or whether Terminal may **find devices on your local network**, choose **Allow**.
4. After switching permissions on, **quit Terminal completely (⌘Q)** and repeat steps 1–2.
5. Terminal now shows the address to open and a 4-digit **PIN**, like this:
   ```
   On the iPad, open Safari and go to:
       http://192.168.1.23:8765
   PIN: 4821
   ```

To **stop**, press **Ctrl+C** in Terminal or close the Terminal window.

## 3. On the iPad (or other tablet)

1. Join the **same Wi-Fi** as the Mac.
2. Open **Safari**, type the address shown in Terminal, and enter the **PIN**.
3. Tap **Share → Add to Home Screen**, then open **OldPad** from the home screen. It opens full screen, and you enter the PIN once more there.
4. Recommended: **Settings → General → Auto-Lock → Never**, and keep the iPad charging. A USB cable is fine for charging, but the picture always goes over Wi-Fi.

**Other tablets and phones:** open the same address in the browser and enter the PIN. Turn off the screen timeout in the device's display settings. If the tablet isn't 4:3 like an iPad, make the extra screen the same shape (for example 1280 × 800) and pick it once with a three-finger tap.

**Old laptop or other computer as the screen:** open the same address in its browser. Its mouse and keyboard work as usual: click, drag, right-click, the wheel, typing in any language, and shortcuts such as Ctrl+C or Shift+click. Copy and paste use the computer's clipboard. A few shortcuts stay with the laptop itself (such as Alt+Tab, or Ctrl+W and Ctrl+T in its browser). For the menu, move the mouse to the very top edge and click **Menu**, or press **Ctrl+Alt+Shift+M**.

| On the tablet | Does on the Mac |
|---|---|
| Tap | Click (tap twice for a double-click) |
| Drag one finger | Click and drag |
| Hold one finger | Right-click |
| Two fingers | Scroll |
| **Three-finger tap** | Menu: choose screen, picture quality (Fast / Balanced / Sharp), control on/off |

Moving things are sent a little blurry so they stay smooth, and they turn sharp as soon as they stop.

## Problems?

| Problem | Fix |
|---|---|
| Black picture | Screen Recording is not allowed for Terminal yet. Switch it on, quit Terminal with ⌘Q, start again. |
| Touch does nothing | Switch on Accessibility for Terminal, quit Terminal with ⌘Q, start again. |
| Tablet can't open the page | Same Wi-Fi, not a guest network. Try the other address Terminal shows (the one ending in `.local`). If the Mac firewall is on, allow Python under System Settings → Network → Firewall → Options. |
| Tablet shows the wrong screen | Three-finger tap → pick the screen. |
| Laggy | Three-finger tap → **Fast**. 5 GHz Wi-Fi helps. |
| Forgot the PIN | It's shown every time OldPad starts. |

Useful options go after the file name when you start it, for example `bash start-mac.command --monitor 2`:

| Option | Meaning |
|---|---|
| `--list` | Show the Mac's screens and their numbers |
| `--monitor 2` | Always show screen 2 |
| `--quality low` | Start in Fast mode (`balanced`, `sharp` also work) |
| `--no-input` | View only: touch, mouse and keyboard do nothing |

---

OldPad Display is free and open source under the MIT License (see `LICENSE`). Source code, updates and issues: https://github.com/eternal-crave/OldPad-Display

*Note:* OldPad Display has been tested on Windows with an iPad mini on iOS 9.3.5. **The Mac version has not been tried on a real Mac yet.** If something goes wrong, copy the text from the Terminal window and send it back.
