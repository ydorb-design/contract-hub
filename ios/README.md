# Contract Hub for iPhone

A small native SwiftUI app for the hub: Today (one thing now, next meeting, timer, hours), Calendar, Tasks, Notes and quick Capture, with reminders on the phone.

## How reminders work

The app asks the hub for `/api/v1/reminders` and schedules them as **local notifications** on the phone. Nothing goes through Apple's push service, so a free Apple ID is enough. It refreshes whenever you open the app, and in the background when iOS allows. iOS holds at most 64 scheduled notifications per app, so the hub sends the next 7 days, capped at 50.

## Install with a free Apple ID

You need a Mac with Xcode, your iPhone and its cable.

1. **Hub**: update the hub (Compose Up on Unraid), then open **Settings > iPhone app** and click **Turn on and show pairing code**. If you use Tailscale, put your Tailscale address in **Address the phone uses**.
2. **Get the code on the Mac**: on GitHub, open this repo, click **Code > Download ZIP**, and unzip it.
3. Open `ios/ContractHub.xcodeproj` in Xcode.
4. **Xcode > Settings > Accounts**, click **+**, and add your Apple ID.
5. In the left sidebar, click **ContractHub** (the blue project icon), select the **ContractHub** target, then the **Signing & Capabilities** tab. Set **Team** to *Your Name (Personal Team)*.
   - If Xcode says the bundle identifier isn't available, change **Bundle Identifier** to something unique, e.g. `design.ydorb.contracthub.yourname`.
6. Plug in the iPhone, unlock it and tap **Trust**. Pick the iPhone in the device menu at the top of Xcode.
7. On the iPhone, turn on **Settings > Privacy & Security > Developer Mode** (it appears once Xcode has seen the phone). The phone restarts.
8. In Xcode, press **Run** (the play button).
9. First time only: on the iPhone go to **Settings > General > VPN & Device Management**, tap your Apple ID under Developer App, and tap **Trust**.
10. Open Contract Hub, then point the iPhone **Camera** at the pairing code on the hub's Settings page and tap the banner. Allow notifications when asked.

### Every 7 days

Free Apple ID installs stop opening after 7 days. The app reminds you the day before (Settings in the app shows the exact time). Plug in the iPhone and press **Run** in Xcode again. Your pairing and settings stay.

Tip: after the first cable install, open **Window > Devices and Simulators** in Xcode and tick **Connect via network**, so you can renew over wifi.

## Away from home

The phone needs to reach the hub. Install **Tailscale** on the iPhone and sign in with the same account as Unraid. Put the Tailscale address (e.g. `http://100.x.x.x:7091`) in the hub's **Settings > iPhone app > Address the phone uses**, then scan the new code.

## For developers

- iOS 17+, SwiftUI, no third-party packages. Xcode 16 or later (the project uses folder-synced groups).
- `-demo` launch argument (or **Look around with sample data** on the pairing screen) loads made-up sample data. Keep sample data generic: this repo is public.
- `.github/workflows/ios.yml` builds the app for the simulator and saves screenshots of each tab as a build artifact.
- API: `app/mobile_api.py` (Bearer token from the `mobile_token` setting).
