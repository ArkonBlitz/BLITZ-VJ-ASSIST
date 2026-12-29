# BLITZ VJ ASSIST

[日本語](README.md)　·　**English**　·　[한국어](README.ko.md)

**Cue a video as soon as the DJ loads the next track in rekordbox.** DJ Sender shows the VJ what's on each deck. The VJ can preview clips, mix two videos with the DJ's faders and send the result to OBS. No screen sharing or track lists in chat are needed.

VJ ASSIST runs independently of [BLITZ PULSE](https://github.com/ArkonBlitz/BLITZ_PULSE). You can work solo or invite up to six remote DJs and choose who's live.

## Downloads

**[Windows prerelease v0.6.0-windows.1](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/releases/tag/v0.6.0-windows.1)** includes the Apple Music and Spotify LOAD fixes. Update **both DJ Sender and the VJ app** from this prerelease, then [check the deck labels](#windows-dj). The VJ ZIP also includes [AutoDeck](#dj-and-vj-on-one-computer) for local tracks. The table below links to the stable release.

| Role | Windows x64 | Mac · Apple Silicon | Mac · Intel |
| --- | --- | --- | --- |
| VJ | [VJ ASSIST](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/releases/latest/download/BLITZ-VJ-ASSIST-Windows.zip) | [VJ ASSIST (beta)](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/releases/latest/download/BLITZ-VJ-ASSIST-macOS-AppleSilicon.zip) | [VJ ASSIST (beta)](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/releases/latest/download/BLITZ-VJ-ASSIST-macOS-Intel.zip) |
| DJ | [DJ Sender](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/releases/latest/download/BLITZ-VJ-ASSIST-DJ-Sender-Windows.zip) | [DJ Sender (beta)](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/releases/latest/download/BLITZ-VJ-ASSIST-DJ-Sender-macOS-AppleSilicon.zip) | [DJ Sender (beta)](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/releases/latest/download/BLITZ-VJ-ASSIST-DJ-Sender-macOS-Intel.zip) |

Download the ZIP for your role and computer. **No separate Python installation is needed.** The source code archives are for developers. The interface starts in Japanese. Select **English** at the top of the VJ console or DJ Sender, including the first-run guide. Each app remembers your language and keeps track and artist names as written.

**Mac builds require macOS 14 or later.** Check About This Mac for your chip. These experimental builds are ad hoc signed, have no Apple notarization and may be blocked by macOS. Automated checks have passed, but the apps haven't been tested with DJ equipment, rekordbox, SYNCROOM or OBS on a physical Mac.

| Your role | What to use | Where to start |
| --- | --- | --- |
| VJ | VJ ASSIST + OBS | [Try a video](#try-a-video), then [invite DJs](#invite-remote-djs) |
| DJ | rekordbox + DJ Sender | [Join a session](#join-as-a-dj) with your private invite |
| Both roles on one computer | rekordbox + VJ ASSIST | [Use local mode](#dj-and-vj-on-one-computer) |

**Sender carries track details and controls.** For audio, the DJ and VJ join the same SYNCROOM room. A VJ can also switch videos manually without Sender.

## Try a video

You only need the VJ app and a local video for this test.

1. **Windows** — Extract the ZIP, open `BLITZ-VJ-ASSIST.exe` and leave the console window open. **Mac** — Move `BLITZ-VJ-ASSIST.app` to Applications, open it and click **Open console**. Keep the launcher open.
2. Open the [VJ console](http://127.0.0.1:8770/) if it doesn't appear automatically. The animated background in PROGRAM is normal. It also appears during silence.
3. Open **Media setup → Video folder → Browse**. Choose a folder, click **Refresh videos** and select a clip to see it muted in PREVIEW.
4. **Go live** sends the clip to the [output](http://127.0.0.1:8770/output) immediately, without a confirmation dialog. For the next clip, use **Queue** to put it in NEXT and **Take next** to switch.

On Windows, click **Stop input** and press **Ctrl+C** in the console when you're done.

## Send video and audio to OBS

Open OBS on the VJ computer and add two sources.

| OBS source | Setting |
| --- | --- |
| Browser | `http://127.0.0.1:8770/output` at **1920 × 1080**. You can use **Copy OBS URL** in the console. |
| Audio Input Capture | Windows — `Yamaha SYNCROOM Driver`. Mac — the Core Audio input receiving SYNCROOM. Allow microphone access when prompted. |

In VJ ASSIST, select the same input in **AUDIO IN** and click **Start input**. Check the meter and make a test recording. Avoid capturing the same mix again through desktop audio.

**If you hear mono on Windows**, try testing left and right separately. On our Windows setup, installing FlexASIO and assigning separate left and right ASIO inputs in SYNCROOM restored stereo. Results depend on the device and routing. Check both the receiving end and the OBS recording.

For VRChat, stream from OBS and give the world's player the **viewer URL** from your streaming service. The `127.0.0.1` address only works on the VJ computer.

## Invite remote DJs

1. Install [cloudflared](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/) on the VJ computer. Check `cloudflared --version` in PowerShell or Terminal, then launch VJ ASSIST.
2. In **Media setup → Sync to DJ track starts**, select **Invite remote DJs (no VPN)** and click **Create invites**.
3. In DJ LINEUP, click **Copy invite** for each slot. Share each code privately with its intended DJ. Up to six DJs can connect ahead of time.
4. Once tracks appear, click **Select live DJ**. You can prepare videos for the next DJ while the current one plays.

The experimental relay uses [Cloudflare Quick Tunnels](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/). Only the relay endpoint is exposed. Ending invitations, restarting VJ ASSIST or leaving all slots disconnected for 15 minutes invalidates the codes.

## Join as a DJ

1. Set rekordbox to a side-by-side two-deck layout. Extract DJ Sender and open `BLITZ-VJ-ASSIST-DJ-Sender.exe` on Windows. On Mac, move `BLITZ-VJ-ASSIST-DJ-Sender.app` to Applications and open it.
2. Paste your personal invite in the guide, review what will be shared and click **Connect & send**. If you used **Skip**, connect from the main window.
3. Load a different track on each deck. Check blue DECK 1 and orange DECK 2 in Sender and confirm the VJ sees the same tracks. If the decks are reversed, swap sides in **Settings** before connecting. Send audio separately via SYNCROOM.

**What the VJ receives** — Track titles and artists, including previews and uncertain matches, plus available playback data and MIDI values, even on standby. Screen matching runs on the DJ computer. Sender doesn't send screen images, audio files, file paths or collection XML to the VJ.

### Windows DJ

For Apple Music and Spotify in the Windows prerelease, enable **Auto match** in Sender. Keep MASTER, track titles and artists visible in rekordbox's side-by-side two-deck view. Load different tracks and compare both deck labels with the same DJ slot on the VJ console. Sender checks the visible fields repeatedly even if the collection or Spotify lookup is delayed.

**LOAD** confirms the track. **PLAY** requires movement in the playback position. If **Streaming title pending** persists, widen the deck view or use **Set track** before playback. The rekordbox 6 and XML-only modes support local tracks only.

Spotify title lookup is on by default for supported streaming setups. It sends public candidate track IDs to Spotify. You can disable it in **Settings** before connecting. Playback detection targets rekordbox 7.2.18 and 7.3.0. PLAY is inferred from position changes. Reading MASTER and position may require administrator privileges. Experimental support for rekordbox 6 covers local track loads only. Streaming and PLAY auto mix are unavailable on that version.

### Mac DJ

Allow Screen Recording for screen matching in **System Settings → Privacy & Security**, then restart Sender and reconnect if needed. Keep rekordbox visible and wide enough to show track names. Load different tracks, for example from Apple Music and Spotify. Playback isn't required. Sender checks the title and artist locally across multiple reads. It needs no streaming account credentials or API keys. Use **Set track** to correct a truncated or misread title.

You can turn off screen matching. For local files opened after connecting, use **Set deck** to assign a candidate. If the list is empty, stop sending, select your exported rekordbox collection XML in **Settings** and reconnect.

Mac Sender doesn't report PLAY or MASTER. Use **Go live** or assign both decks and select **Channel faders** or **Both faders**. PLAY auto mix requires a supported Windows DJ setup.

## DJ and VJ on one computer

### AutoDeck on Windows

**Load a local track in rekordbox to prepare its video. Press PLAY on the DDJ-FLX4 to start it, then use the channel faders to blend the two decks.** You can skip the invitation, DJ Sender and separate Bridge.

1. Keep both deck titles visible in rekordbox. Leave its window open and unminimized.
2. Run `Start-VDJ.bat`. If your release ZIP doesn't have it, extract the [main source ZIP](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/archive/refs/heads/main.zip) and run `setup.bat` once with 64-bit Python 3.11 installed. Leave the console open. In the [VJ console](http://127.0.0.1:8770/), keep MIXER on **Channel faders** and move both faders once.
3. Load a track and check its deck, title and video match in DJ LOAD. When you see **Waiting for PLAY**, press that deck's physical **PLAY** button. **PLAY received** confirms the MIDI input. The left channel controls Deck 1 and the right controls Deck 2.
4. Add `http://127.0.0.1:8770/output` as an OBS browser source. To test, raise both faders and press PLAY only on Deck 2. You should see only Deck 2 while Deck 1 waits. Set up audio separately in OBS.

AutoDeck keeps manual assignments. For automatic selection, it checks the exact title and artist in VJ DB first, then BLITZ PULSE if enabled and no exact VJ DB entry exists. It requires one usable match. Choose manually for partial or multiple matches. **File changed** and **File match** use files open in rekordbox and the two deck labels. **Screen match** uses the visible labels and collection. **Checking load** hides the old video on that deck while the new track is identified.

Only the FLX4's MIDI PLAY button releases a waiting video. Moving a fader or clicking play in rekordbox leaves it cued. Local and YouTube videos loop. Pausing the track doesn't pause the video, and pressing PLAY again won't restart it. A different track resets just that deck.

The packaged launcher runs `BLITZ-VJ-ASSIST.exe --auto-decks`. Both packaged and source versions of `Start-VDJ.bat` use `%LOCALAPPDATA%\BLITZ VJ ASSIST`. If VJ ASSIST is running, the launcher reopens its console. Quit the current instance first to switch modes.

### Standard launch with Bridge

On Windows, open rekordbox and run both `Start-Bridge.bat` and `BLITZ-VJ-ASSIST.exe` from the VJ ZIP. The Mac app includes the Bridge and uses screen matching. Select **DJ + VJ on one computer (local only)** and click **Connect DJ**. Solo mode needs no invite or Sender.

If you're alternating with remote DJs, take a slot yourself, connect with Sender and assign **Me (this device)** in the volume settings.

## Match a track to a video

1. Click a track in DJ LOAD. Check the DJ and deck number.
2. Preview a local video or a result from YouTube or Niconico. Use **Check URL** if you have a link.
3. **Save to VJ DB** remembers the pairing. **Assign once** clears when the deck changes tracks.
4. For supported Windows playback data, change **Link off** in MIXER to **PLAY auto mix**. Saving a match during playback can immediately put it on air. Keep the link off during setup. **For AutoDeck and the FLX4 PLAY button, keep Channel faders selected.**

In PLAY auto mix, manual assignments take priority. Saved matches ignore whitespace in titles and artists and prefer an exact match. If the first five characters of each field identify just one video, it can also be used automatically. Choose manually when multiple videos match. **Use videos saved in BLITZ PULSE** reads a detected local database without changing it.

### Mix two decks

Assign a video to each deck and move both channel faders and the crossfader once before going live. Check that the blend follows the controls. A dash means no value has arrived. Zero means closed.

| Controller | Support |
| --- | --- |
| DDJ-FLX4 / FLX2 | CH 1 and 2 faders and crossfader. FLX2 was tested with simulated signals. |
| DDJ-FLX10 | Experimental CH 1 and 2 faders, crossfader and A / THRU / B assignments. No CH 3 or 4. |
| Other MIDI devices | Use `Setup-MIDI.bat` in the Windows VJ ZIP to learn the three faders. |

On FLX10, toggle each assignment and restore it before audio starts. Check Sender. THRU bypasses the crossfader. `A*` and `B*` are provisional values until signals arrive. This hasn't been verified on FLX10 hardware. Use **Channel faders** if the assignments don't match.

## If you hear a DJ on standby

Selecting the live DJ alone doesn't change the SYNCROOM mix. Set up volume control separately.

1. In DJ LINEUP, open **SYNCROOM volume link** and click **Set up port**. Mac uses a virtual CoreMIDI port.
2. Enable MIDI control in SYNCROOM's general settings. Set MIDI IN to `VJ ASSIST Receive` and MIDI OUT to `--`.
3. Match each remote DJ with their current SYNCROOM member number and click **Apply and link**. For your own slot select **Me (this device)**. **Link my monitor volume too** mutes your own monitor on standby without changing the level sent to the room.

For example, assign DJ 1 to member 1 only if the remote DJ is currently shown as member 1. If you're DJ 6, assign your own slot to **Me (this device)**. Unassigned members remain audible. Recheck numbers after people join, leave or reorder. Turning the link off leaves the last levels in place.

## Troubleshooting

| Symptom | Check first |
| --- | --- |
| Console won't open | Read the Windows console or Mac launcher message. Stop any other copy running from source. |
| Stale title or unknown deck | Check the two-deck layout, screen matching and left/right settings. Use **Set track** or **Set deck**. |
| Track appears but video doesn't change | Check **Channel faders** and **PLAY received** in [AutoDeck](#dj-and-vj-on-one-computer), or the live DJ and PLAY auto mix for remote DJs. Check HOLD, assignments, fader levels and OBS loading. |
| Only OBS buffers | PREVIEW and OBS play separate streams. Try a local clip and refresh only the affected OBS browser source if needed. The clip may restart. |
| Invite fails | Check for an occupied slot, an expired code or missing cloudflared. Create fresh invites if everyone was offline for 15 minutes. |

## Updates and development

### Windows settings and updates

Open `%LOCALAPPDATA%\BLITZ VJ ASSIST` in File Explorer. Track and video pairings are stored in `data/assist-v1.sqlite3`. Video files stay in their original folders.

- **Update** — Quit VJ ASSIST and Bridge, back up the settings folder and extract the new ZIP to a separate folder. Start the new EXE and refresh the OBS browser source.
- **Move from a source installation** — Before the first EXE launch, stop the source version, create the settings folder and copy your existing `data` folder into it. Avoid overwriting an existing installation. Settings and databases aren't migrated automatically.

### Windows source and builds

Extract the [source ZIP](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/archive/refs/heads/main.zip). Install [64-bit Python 3.11](https://www.python.org/downloads/windows/), then run `setup.bat` followed by `Start-VDJ.bat` for AutoDeck or `start_assist.bat` for standard mode. Use `start_bridge.bat` for a standard local connection, `setup_assist_midi.bat` for MIDI learning and `start_sender.bat` for Sender. The command-line `start_assist_dj.bat` needs a separate Bridge.

Run the tests in PowerShell after setup. Browser tests require Node.js.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
node --test tests/test_assist_output.mjs tests/test_assist_preview.mjs
```

Build the Windows ZIPs in `dist/` with these commands.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\scripts\package_assist_vj.ps1
.\scripts\package_assist_dj.ps1
```

### macOS builds

Run **Mac VJ ASSIST** or **Mac DJ Sender** in GitHub Actions. The workflows build for Apple Silicon and Intel separately, extract the apps and run self-tests. Sender also tests encrypted loopback.

For a local build, use Xcode's Swift compiler, the macOS 14 SDK or later and Python 3.11 with Tk. In a fresh virtual environment, build the VJ app with these commands.

```sh
python -m pip install --only-binary=:all: -r requirements-mac-vj.txt
python scripts/package_mac_dj.py --vj
```

For DJ Sender, start in the repository root and create a separate environment.

```sh
python3.11 -m venv .venv-mac
.venv-mac/bin/python -m pip install --only-binary=:all: -r requirements-mac-dj.txt
.venv-mac/bin/python scripts/package_mac_dj.py
```

Look in `dist/` for the ZIP ending in `macOS-AppleSilicon.zip` or `macOS-Intel.zip`.

## External services and license

Local matching needs no API key. To search via the YouTube Data API, set your own `YOUTUBE_API_KEY` in `.env`. Embedding restrictions or network conditions may prevent playback. Use music and videos you have permission to share and follow the terms of each service.

[GPL v3](LICENSE) · [Third-party components and services](THIRD_PARTY_NOTICES.md) · [Audio fingerprints, LIVE FX and advanced settings (Japanese)](docs/VJ_ASSIST.md) · [Mac DJ guide (Japanese)](docs/DJ_Mac.txt) · [Mac VJ guide (Japanese)](docs/VJ_Mac.txt) · [Windows DJ guide (Japanese)](docs/DJ_Sender.txt)
