# The iPhone app: build, install and test runbook

**Status: P-1 to P-6 built (2026-12-20) and tested in the simulator only; nothing has run on a
phone.** The project, the wire codec, the server, the capture (ARKit, Core Motion) and the status
model are in `apps/iphone/` (RFC-0047 P-1 to P-6); the on-phone proofs are section 2b. The app is decided
([RFC-0046](../../docs/rfc/RFC-0046-bring-your-own-sensor.md), "Amendment of 2026-12-20", step
IP-3); this runbook says how it will be built, installed and tested, so the first session does not
re-learn what two other projects already paid for.

**Where the facts come from.** Two sibling projects shipped iOS apps, and this runbook borrows
from them. Both are **Capacitor web-shell apps** (a web app in a WKWebView), **not native Swift**:
only their signing, device, Xcode and TestFlight facts transfer. Their web, Capacitor and fastlane
parts do not. One borrowed native piece is close to ours: Orrery's ARKit plugin. Every borrowed
fact cites its file, in `/work/orrery/main` (Orrery) or `/work/closelistening/main`
(Close Listening, "CL"). A fact marked **not tried** comes from Apple's documentation only.

## 1. What it is, and what is built

Decided (RFC-0046 I2): a native Swift app on the operator's iPhone 15 Pro, in this repository at
`apps/iphone/`, built in Xcode on the operator's Mac (not in CI), signed with the operator's paid
Apple developer account. It runs an ARKit session with scene depth (colour, LiDAR depth and its
confidence, pose, intrinsics) and Core Motion (IMU), and streams them over Wi-Fi from a WebSocket
server on the phone (Apple's Network framework, no third-party code). It speaks the phone wire,
version 1: [`apps/phone/WIRE.md`](../phone/WIRE.md).

| Part | State (2026-12-20) |
| --- | --- |
| The wire and its Python codec (`outpost_sensor/phonewire.py`) | built (IP-1) |
| The phone simulator (`libs/sensor/tests/phone_sim.py`) | built (IP-1) |
| The `iphone` driver and its three channels | not built (IP-2) |
| The app, this runbook's subject | P-1 to P-6 built, simulator-tested only (RFC-0047); on-phone proof pending (2b) |
| First run on the phone, then Promote of `sensors/iphone15pro` | the operator (IP-4) |

Not verified anywhere: the depth and IMU rates, Wi-Fi throughput with all streams on, the
battery's life with ARKit running (RFC-0046 I4, "Not verified").

## 2. Prerequisites

- A Mac with a current Xcode. Orrery's guide asks for Xcode 26+ and the licence accepted:
  `sudo xcodebuild -license accept`; check with `xcodebuild -version`
  (Orrery `docs/guides/mobile-build-and-deploy.md` section 1). CocoaPods is a Capacitor need and
  does not apply to a plain Swift project.
- The paid Apple developer team, and its 10-character team id (kept by the operator; not in this
  repository).
- The iPhone 15 Pro, unlocked, cable-connected, trusting the Mac. CL's check that it is usable:
  `xcrun devicectl list devices` shows it as `available (paired)`, and `xcodebuild
  -showdestinations` lists it (CL `Makefile`, target `ios-device-install`).
- Developer Mode on the phone: **not from either project, and not checked against Apple's
  pages**; expect it may be needed for a first development install.
- The phone and the machine running the reader on the same Wi-Fi network. The reader is given the
  phone's address (RFC-0046 I2); there is no discovery.

## 2a. What was built and how it was tested (RFC-0047 P-1 to P-6)

The project is `apps/iphone/PhoneSensor.xcodeproj` (Xcode 16+ synchronized folders, so a new Swift file
in `PhoneSensor/` or `PhoneSensorTests/` needs no project edit), scheme `PhoneSensor`, Swift 6 language
mode, iOS 17.0, iPhone only, no packages. Debug has bundle id `io.github.chipi.robotics-lab.iphone.dev`
and name "Phone Sensor Dev"; Release has the id without `.dev` and "Phone Sensor". The tests bundle
`apps/phone/golden/` as a folder reference. The simulator build alone contains `SyntheticSource`
(`#if targetEnvironment(simulator)`): the device build has no synthetic frames (checked with `nm`
on a Release `iphoneos` build: 0 symbols).

Tried on a Mac with Xcode 27.3 and the iOS 27.2 simulator, from the repository root:

```bash
cd apps/iphone
DD=.build    # git-ignored; delete it first if a compile fails with missing .pcm files
xcodebuild -project PhoneSensor.xcodeproj -scheme PhoneSensor -configuration Debug -sdk iphonesimulator \
  -destination "platform=iOS Simulator,name=iPhone 17" -derivedDataPath $DD CODE_SIGNING_ALLOWED=NO build
xcodebuild -project PhoneSensor.xcodeproj -scheme PhoneSensor -configuration Debug -sdk iphonesimulator \
  -destination "platform=iOS Simulator,name=iPhone 17" -derivedDataPath $DD CODE_SIGNING_ALLOWED=NO test
# result: "Executed 59 tests, with 0 failures" and "** TEST SUCCEEDED **" (P-6; P-3 had 25)
xcodebuild -project PhoneSensor.xcodeproj -scheme PhoneSensor -configuration Release -sdk iphoneos \
  -derivedDataPath .build-dev CODE_SIGNING_ALLOWED=NO build     # the device build compiles, unsigned
UDID=$(xcrun simctl list devices available | grep 'iPhone 17 (' | grep -o '[0-9A-F-]\{36\}')
xcrun simctl boot $UDID && xcrun simctl bootstatus $UDID -b
xcrun simctl install $UDID $DD/Build/Products/Debug-iphonesimulator/PhoneSensor.app
xcrun simctl launch $UDID io.github.chipi.robotics-lab.iphone.dev
xcrun simctl io $UDID screenshot screen.png
xcrun simctl terminate $UDID io.github.chipi.robotics-lab.iphone.dev; xcrun simctl shutdown $UDID
```

The app listens on port 8765 (a busy port falls back to one the system picks, and the screen says so).
The simulator shares the Mac's network, so the reader on another machine reaches it at the Mac's
address and port: `outpost-sensor check --device iphone --serial <MAC_ADDRESS>:8765` passed there
(63 passed, 0 failed, over the tailnet), with the synthetic source's sizes and rates, which are not
the phone's. Not tried: the Release build with signing, a device install, the local-network prompt.

A simulator launch with `-real-source` (after the bundle id) runs the device source instead of the
synthetic
one: it offers only `status`, since the simulator has no ARKit or motion hardware, and the screen
says so.

## 2b. On the phone: first run (the operator's; RFC-0047 P-4 to P-6)

Nothing here has run. Build and install per section 5, open the app in the foreground, accept the
camera
and local-network prompts, then from this repository (`ADDR` and `PORT` are on the phone's screen):

1. **Wire and streams (P-4).** The screen must show no "Needs attention" row (a LiDAR phone).
   `outpost-sensor check --device iphone --serial ADDR:PORT --report iphone-check.txt` passes for
   colour
   and depth (and confidence). Colour should be 640 x 480 at about 15 Hz, depth 15 Hz; read the
   rates
   on the screen's Streams rows and compare with the reader's. Note the depth size `hello` says
   (an assumed 256 x 192) against the frames' real size.
2. **Units and frames (P-5, section 7 item 4).** Start `imu` and `pose` from the reader. Phone flat,
   face up:
   `accel_mps2` z is about **-9.81** (Core Motion's sign, kept as is; ROS expects +9.81, a reader
   question).
   Turn it left about the vertical: `gyro_rps` z is positive. `mag_ut` is null until Core Motion
   calls the
   field calibrated. Pose: column-major, translation in the last four numbers, +y up; walk 1 m
   forward and
   check the translation. Check that colour, depth, IMU and pose `t_ns` share one clock (a flick of
   the
   phone seen in the IMU and in the pose within tens of milliseconds). Cover the camera: the pose
   goes
   `limited`, the reader withholds it (counted), and the Workshop shows the pose only while
   `normal`.
3. **Interruption.** Start `pose`, press the side button to leave the app: the reader gets one pose
   `not_available`; on return the screen says when it came back and the stream resumes.
4. **Status and the hour (P-6).** `outpost-sensor serve --device iphone --serial ADDR:PORT` with all
   streams, an hour on the desk, screen on (it stays on by itself while streaming); read `streams.list`'s
   `telemetry` for thermal, battery and CPU, and keep the reader's record. Record what the thermal state
   reaches and the battery drain (E1, E2, E4).
5. **A VoiceOver walk.** Settings, Accessibility, VoiceOver on; swipe through the whole screen: every
   row reads its title then its value. Repeat at the largest Dynamic Type size (rows stack) and in dark
   mode.
6. **Errors.** Camera off in Settings: ask for colour, the screen names the fix. Wi-Fi off: "No Wi-Fi
   address". A second reader: refused with an error.

## 3. Project setup

Decisions here are proposals until the operator settles them.

### Bundle ids and names

iOS identifies an app by **bundle id alone**: a local build with the shipped id replaces the
TestFlight app on the home screen instead of sitting beside it (CL
`docs/guides/MOBILE_STORE_RELEASE_RUNBOOK.md`, "The debug build has its own identity"). CL's
answer, and ours: the Debug configuration gets its own bundle id, display name and icon, and the
two apps then have separate storage.

| | Release | Debug |
| --- | --- | --- |
| bundle id | `io.github.chipi.robotics-lab.iphone` (proposed) | the same, plus `.dev` |
| display name | Phone Sensor (proposed) | Phone Sensor Dev (proposed) |
| icon | the full icon | a muted one, as CL does (optional) |

Set them per build configuration (`PRODUCT_BUNDLE_IDENTIFIER`, and `CFBundleDisplayName` in
Info.plist as `$(...)` of a build setting), as CL does for `app.closelistening.player(.dev)`.
The bundle id is registered as an App ID in the Apple developer portal: creating one is a
**portal write**, and the first build of a new id is the case that needs sign-in or an API key
(section 5; CL `Makefile`, `ios-device-install`, comment at the top of the recipe).

### Signing

Automatic signing, team set once, never a profile checked in:

- In Xcode: the app target, Signing & Capabilities, the team, "Automatically manage signing"
  (Orrery `docs/guides/mobile-build-and-deploy.md` section 5, "Manual (Xcode)": this step needs the
  Apple ID and cannot be scripted).
- On the command line: `DEVELOPMENT_TEAM=<team id> CODE_SIGN_STYLE=Automatic
  -allowProvisioningUpdates` (CL `Makefile`, `ios-device-install`).

## 4. Info.plist keys

| Key | Value | Why | Source |
| --- | --- | --- | --- |
| `NSCameraUsageDescription` | a sentence on why | ARKit refuses to start without it | Orrery `ar-bridge/README.md`, "Build steps" 3; Orrery `Info.plist` has one |
| `NSLocalNetworkUsageDescription` | a sentence | the app listens on the local network | **not from either project: from Apple's documentation, not yet tried** |
| `NSBonjourServices` | only if we advertise | we do not: the reader is given the address | **not from either project: from Apple's documentation, not yet tried** |
| `ITSAppUsesNonExemptEncryption` | `false` | skips the export-compliance prompt on each upload | Orrery `Info.plist` and its guide section 5; CL sessions |

Notes:

- Orrery's and CL's apps ask for a camera and, in Orrery, a location; neither runs a server on the
  phone, and neither Info.plist has a local-network key (Orrery `ios/App/App/Info.plist`).
- Apple on `NSLocalNetworkUsageDescription`: any app that uses the local network, directly or
  indirectly, should include it, including direct unicast or multicast connections to local hosts
  (<https://developer.apple.com/documentation/bundleresources/information-property-list/nslocalnetworkusagedescription>).
  Whether a listening server (not a client) triggers the prompt, and what the prompt does to the
  first connection, are **not tried**: expect the first reader connect to need the prompt accepted
  on the phone.
- Apple on `NSBonjourServices`: an array of Bonjour service types the app browses
  (<https://developer.apple.com/documentation/bundleresources/information-property-list/nsbonjourservices>).
  Add it, with a service type, only when we add discovery. RFC-0046 I2 leaves discovery out: it
  would need a new dependency on the reader's side.
- `ITSAppUsesNonExemptEncryption`: Apple says to set it to NO when the app uses no encryption or
  only exempt encryption; without the key, App Store Connect asks the questionnaire on each upload
  (<https://developer.apple.com/documentation/bundleresources/information-property-list/itsappusesnonexemptencryption>).
  Our wire is plain `ws://` on the LAN, which is no encryption of ours. That reading is mine, not
  checked against Apple's export-compliance text; the operator confirms before any upload.
- Whether Core Motion's IMU needs a usage key: **not verified**; check on the device.

## 5. Build and install

### From Xcode

Open the project, choose the phone as the destination, set the team (section 3), Run. First run on
the phone: trust the developer in Settings if iOS asks (Apple behaviour, not from either project;
not tried here).

### From the command line

CL's working recipe, reduced to what applies (CL `Makefile`, `ios-device-install`; the Capacitor
and web steps dropped):

```bash
UDID=<from `xcodebuild -showdestinations` or `xcrun devicectl list devices`>
DD="$TMPDIR/iphone-dd"        # a fresh, session-scoped derived-data dir
xcodebuild -project apps/iphone/<Name>.xcodeproj -scheme <Scheme> -configuration Debug \
  -destination "platform=iOS,id=$UDID" -derivedDataPath "$DD" \
  -allowProvisioningUpdates DEVELOPMENT_TEAM=<team id> CODE_SIGN_STYLE=Automatic build
xcrun devicectl device install app --device "$UDID" \
  "$DD/Build/Products/Debug-iphoneos/<Name>.app"
```

- `<Name>` and `<Scheme>` do not exist yet; the project is not created.
- **No Apple ID in Xcode on that Mac:** pass an App Store Connect API key to `xcodebuild`:
  `-authenticationKeyID <id> -authenticationKeyIssuerID <issuer> -authenticationKeyPath
  <AuthKey_id.p8>`. Without it CL's first build of a new bundle id failed with `No profiles for
  <bundle id> were found` (CL `Makefile`, `ios-device-install`, the comment block).
- The key: App Store Connect, Users and Access, Integrations, App Store Connect API, role App
  Manager (Orrery guide section 5). The `.p8` downloads **once**; keep it outside the repository
  and gitignore any `*.p8` (Orrery guide section 5; CL `docs/guides/MOBILE_STORE_RELEASE_RUNBOOK.md`,
  "iOS to TestFlight").
- An App Store Connect key and an APNs key are both `.p8` files and are **not interchangeable**;
  the wrong one gives `403 InvalidProviderToken` (CL runbook, "The `.p8` trap"). We use no push, so
  only the ASC key matters.
- **A stale derived-data directory broke compiles** in CL (module `.pcm` files that no longer
  existed). CL clears it and retries once (CL `Makefile`, `ios-device-install`). Use a fresh or
  session-scoped one, under `$TMPDIR`, not `/tmp` (the operator's rule, `~/.config/AGENTS.md`).

### Before each device test

Reinstall, then check what is installed, as CL does: its device tier tests whatever is on the
phone, and a whole contact sheet was once reviewed from a build two fixes old (CL
`docs/guides/MOBILE_E2E_TESTING.md`, "The one thing that causes the most lost time"). List the
installed apps with `xcrun devicectl device info apps --device <UDID>` (**not from either project;
not tried**) and compare the version and build number with the one just built.

## 6. Keeping the phone working while it streams

- **Screen on.** Set `UIApplication.shared.isIdleTimerDisabled = true` while streaming. Apple: the
  default is false; apps with no touch input (games, accelerometer only) can set it to true to
  avoid system sleep
  (<https://developer.apple.com/documentation/uikit/uiapplication/isidletimerdisabled>).
  **Not from either project; not tried.** Set it back to false when the stream stops. Whether it
  holds with the phone locked on a robot, and the heat and battery it costs, are **not verified**.
- **ARKit stops in the background.** Apple, on `sessionWasInterrupted`: a session is interrupted
  when camera capture is not available, for example when the app is in the background or there
  are several foreground apps
  (<https://developer.apple.com/documentation/arkit/arsessionobserver/sessionwasinterrupted(_:)>).
  So the app must stay in the foreground, screen on, for the stream to run. Implement the
  observer so the app reports the interruption and the tracking state on the wire
  (`pose.tracking`, WIRE.md) rather than going silent. **Not tried.**
- Scene depth exists only on LiDAR devices; call the configuration's `supportsFrameSemantics`
  check first (<https://developer.apple.com/documentation/arkit/arframe/scenedepth>). The 15 Pro has
  LiDAR.
- Orrery's `ar-bridge` plugin is the closest code to ours: an `ARSession` with world tracking,
  `simd_float4x4` to pose conversion, and its file split (session manager, pose emitter), in
  `ios/App/App/Plugins/ar-bridge/README.md`. Its README says it was **written without Xcode** and
  needed verification on a device; read it for structure, not as proof that it works. It has no
  scene depth, no IMU and no server.

## 7. Testing

Order, cheapest first.

1. **The reader side, no phone.** The Python phone simulator speaks WIRE.md with synthetic data.
   `make test-sensor` runs its connection test (`libs/sensor/tests/test_phone_sim.py`, the codec's
   `test_phonewire.py`). This is the reader's check, not the app's.
2. **The simulator, UI only.** The simulator has **no camera and no LiDAR**, so ARKit capture is
   checkable only on the device (Orrery `ar-bridge/README.md`: "ARKit can't run in the
   simulator"). A simulator build is worth running for layout and the server's start and stop.
   CL's headless form, for a build without signing: `xcodebuild ... -sdk iphonesimulator
   -destination 'platform=iOS Simulator,name=<iPhone>' -derivedDataPath <dir>
   CODE_SIGNING_ALLOWED=NO build`, then `xcrun simctl boot`, `install`, `launch`
   (CL `web/learning-player/docs/capacitor-build-runbook.md` section 5). Whether our ARKit target
   compiles for the simulator SDK is **not tried**.
3. **The device, the wire.** With the app running in the foreground on the phone, from this
   repository:

   ```bash
   outpost-sensor check --device iphone --serial <PHONE_IP>:<PORT>
   ```

   The `iphone` driver is built (IP-2a) and passes this against the simulator; it has not met a
   phone. The app shows its address and port on screen (a design requirement of ours, since there is
   no discovery). Add `--report FILE` to keep the check for Promote.
   The same reader, `outpost-sensor serve --device iphone --serial <PHONE_IP>:<PORT>`, named in
   the Workshop's installation file, is how the Workshop sees the phone (Discover, the unit page,
   Promote of `sensors/iphone15pro`; `apps/workshop/CONTRACT.md`, "The iPhone at the desk"); the
   Workshop's page test runs it against the simulator, not a phone.
4. **The device, the units and frames.** WIRE.md says the iOS frames are **not verified on a
   device**. The first run checks: the depth's size and units (RFC-0046 gives 256 x 192 by a
   third-party document; Apple's pages read give none), the confidence values (0 to 2), the pose's
   column-major order, and that colour, depth, IMU and pose `t_ns` share one clock.
5. **The robot** (IP-5) is the operator's: no robot is moved without the operator's go
   (`AGENTS.md`, project rule 6).

## 8. TestFlight (optional)

Not needed for one phone: a Debug or development-signed build installed over the cable is enough.
Use TestFlight only if the build must outlive a development profile or go to a second phone.

- Each upload spends a **build number** and is outward-facing: **the operator's go for each one**
  (CL `.claude/skills/mobile-release/SKILL.md`, "Ship to testers").
- The route: create the app record in App Store Connect for the release bundle id (TestFlight
  accepts no build before it exists), then Product, Archive, Distribute App, App Store Connect in
  Xcode (Orrery guide section 5). Fastlane automates it in both projects; we add none (a new
  dependency; ask first). Builds appear for internal testers in about 15 to 30 minutes (Orrery
  guide section 5).
- A store build is a Release build with the release bundle id, not the `.dev` one (CL runbook,
  "The two build types").

## 9. Pitfalls

Each with its source.

- **A new bundle id fails with `No profiles for <id> were found`** unless Xcode is signed in or an
  ASC key is passed; the key was present but its path was resolved wrongly, which looked the same
  (CL `Makefile`, `ios-device-install`, the comments). Check the key path is absolute.
- **Sharing the release bundle id** replaces the TestFlight app (CL `MOBILE_STORE_RELEASE_RUNBOOK.md`).
- **A stale derived-data dir** breaks compiles with missing `.pcm` files (CL `Makefile`).
- **ASC key versus APNs key**: not interchangeable, `403 InvalidProviderToken` (CL runbook).
- **The `.p8` downloads once**: lose it, mint another (Orrery guide section 5; CL runbook).
- **Never commit the key or an env file that names it** (Orrery guide: `.env.beta` and `*.p8`
  gitignored). Global rule: `~/.config/AGENTS.md` section 1.
- **Testing the wrong build**: suites run on whatever is installed; reinstall and check first
  (CL `MOBILE_E2E_TESTING.md`).
- **No camera or LiDAR in the simulator**: ARKit is device-only (Orrery `ar-bridge/README.md`).
- **Code written without Xcode** needed on-device verification before anything was claimed (Orrery
  `ar-bridge/README.md`). Do the same: nothing is "works" until it ran on the phone.

## 10. Not covered

- The app's design (the Swift types, threading, the frame rate it can sustain). That belongs to
  IP-3, not to this runbook.
- Whether Developer Mode, local-network permission and the idle timer behave as Apple's pages read
  on the 15 Pro: none was tried.
- A CI build of the app: decided against (RFC-0046 I2: built in Xcode on the operator's Mac).
- Public App Store release, and Orrery's web-shell sharp edges (its guide section 4): out of scope.
