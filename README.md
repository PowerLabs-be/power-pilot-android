# Power Pilot for Android

Power Pilot for Android is the official Home Assistant app plus a thin layer. This repository holds only that layer, not the source of the app: GitHub gets the official source, applies the layer and builds the app.

Based on Home Assistant (Apache-2.0). Not affiliated with or endorsed by the Open Home Foundation or Nabu Casa, see [NOTICE](NOTICE).

**This is a test app.** It is called "Power Pilot Test" and installs next to the official app. It is not in a store.

## Install it on a phone

1. Open [Actions > Build](https://github.com/PowerLabs-be/power-pilot-android/actions/workflows/build.yml?query=branch%3Amain) in the browser of the phone and log in to GitHub. The app of GitHub can't download this.
2. Open the newest green run. At the bottom, under "Artifacts", is `Power-Pilot-Test-<version>.apk`. It stays there for 14 days. After that, choose **Run workflow** for a new one.
3. Open the downloaded file. Android asks if the browser may install apps: allow it. Google may warn about an unknown app.
4. Open "Power Pilot Test", choose your server and log in. To use the location, tap **Share my location**. Then choose "While using the app", and "Allow all the time" on the page after that, and go back. Say yes to the other questions and to notifications.

For an update, install the new file over it. You stay logged in. Android refuses a file from a pull request, because that has another key every time: remove the app first.

Did you have the app before `-pp5`? Then open it once after the update, while it can reach your server. Now your server can also send notifications through Google, so they arrive outside your home too. On Android 13 or newer, the app also keeps its connection to your server open, like before. You don't need that any more: open the settings of the app, tap your server, **Persistent connection**, and choose "Never".

Did you have the app before `-pp3`? Then it does not ask for the location. Open the settings of the app, **Manage sensors**, and turn on "Background location", "Location zone" and "Single accurate location".

Do you get no notifications? Open the settings of the app, tap your server, **Persistent connection**, and choose "Always". Then they come straight from your server, without Google. This can help on a phone that has something else instead of Google, such as microG.

Does a notification come late? Android can hold it back while the phone lies still with the screen off. For an alarm, put `priority: high` in the field `data` of the action that sends the notification.

Is the location wrong? Open the settings of the app, **Troubleshooting**, **Location tracking**, and turn on "Use location history". The app then keeps a list of every place for two days. It is off at the start, because Android can copy that list to the Google account with its backup.

With the official app on the same phone, Android asks which one opens a `homeassistant://` link.

### What it can't do yet

| | Now |
|---|---|
| Phones without Google, such as a newer Huawei | No location, and the app can't see if you walk or drive. Notifications only arrive while the app can reach your server. It keeps a connection open for that, and Android shows "Connected to Power Pilot". It needs "Background access" in the settings of the app, or Android closes it to save the battery |
| Watch and car | No app for a watch, no Android Auto. The app only knows if the phone is connected to a car |
| Adding Matter devices or a Thread network with the phone | Google wants to know an app first, and we did not ask |
| Notifications of other apps | The app can't read them, so those four sensors and the command `command_media` don't work. Google blocks an app from a website that can do that. For the store, `read_notifications` in [pins.json](pins.json) brings it back |
| Health data, and the list of all apps on the phone | Left out, Google only allows that for other kinds of apps |
| Links of `my.home-assistant.io` | They open in the browser. Android asks that website which app may open them |
| NFC tags that the official app wrote | They open the official app, or its page in the store. Write them again with this app |

## Change something

| You want to change | Do this |
|---|---|
| The name or an address | [pins.json](pins.json), the only place that has them. For the push server, see [below](#when-the-push-server-gets-another-address) |
| The id | [pins.json](pins.json). Firebase and the push server have to know it too: add it to `apps` in `google/main.tf` of `power-pilot-push`. Then download the new `google-services.json` in the [Firebase console](https://console.firebase.google.com/project/power-pilot-app) |
| A text | Add it to `own` in [transform/texts.json](transform/texts.json), with `en`, `nl`, `fr` and `de` |
| A color | The table in [transform/colors.py](transform/colors.py). A test wants each teal as bright as its blue, so texts stay easy to read. For the buttons, also change `BUTTON` in [images/draw.py](images/draw.py) and run `python3.14 images/draw.py`. The web interface has the same colors, so change them there too |
| The logo | Change [images/draw.py](images/draw.py) and run `python3.14 images/draw.py` |
| How the app works | An edit in [transform/apply.py](transform/apply.py). It names the exact text that it replaces. A whole file of our own goes in `transform/overlay` |
| The dashboard, or the page to log in | Those are not in the app. They come from the server: `power-pilot-frontend` |

Then raise `rebuild` in `pins.json`, push to a branch and open a pull request. GitHub builds the app and tries it on an emulator. After the merge, the new app is at [Install it on a phone](#install-it-on-a-phone).

`rebuild` goes from 1 to 9. Android does not install an older version over a newer one, so it never goes down for the same official version.

### When the push server gets another address

The app tells the address to the server at home, and that one sends every notification to it. So a server at home only uses the new address after somebody opens the new app.

1. Let the old address work too. Without that, people get no notifications until they have opened the new app.
2. Write the new addresses in `push_url` and `rate_limit_url` in `pins.json`, and raise `rebuild`.
3. Ask everybody to install the new app, and to open it once while it can reach the server at home.
4. Stop the old address when nobody uses it any more. Google Cloud Run shows how many requests a server gets.

## Follow a new version of the official app

The workflow [Upstream](.github/workflows/upstream.yml) looks every day and opens an issue when there is a new stable version. The issue says if our layer fits on it. Then:

1. Make a branch, and write the new version in `pins.json`. This also sets `rebuild` to 1:

   ```bash
   python3.14 transform/fetch.py --pin <version>
   ```

2. Try the layer on it. This needs no Android tools:

   ```bash
   rm -rf work
   python3.14 transform/fetch.py work/app         # gets the official source
   python3.14 transform/apply.py work/app         # applies our layer
   python3.14 transform/gate.py source work/app   # looks for what is left of the old name
   ```

3. When one of them stops, it says what to look at:

   | Message | What to do |
   |---|---|
   | `<file>: expected 1x, found 0x` | The text that an edit in `transform/apply.py` replaces has changed. Look at the file in `work/app` and change the edit. For a color, change the table in `transform/colors.py` |
   | `<file>: the official file is another one now` | We have our own version of that file in `transform/overlay`. Look if the change matters for ours, then write the new number in `REPLACED` in `transform/apply.py` |
   | `new text, add it to rename, keep or own` | A new text with the name Home Assistant. Choose in `transform/texts.json`: `rename` for our name, `keep` when it is about Home Assistant itself, `own` for a text of our own |
   | `write our own text in transform/texts.json for` | The name does not fit in a Dutch, French or German sentence. Write that sentence in `own` |
   | `new image` or `changed image` | Look at it. Is it a logo, or a picture with the blue of Home Assistant? Then draw ours in `images/draw.py`. Then run `python3.14 transform/images.py --seen <folder>`, with a folder that has the official source without our layer |
   | `gate: ...` | A name, link, logo, permission or library that the edits don't know. Add an edit, or allow it in `transform/gate.py` with the reason. For a color, add the file in `transform/colors.py` |
   | `gate: ... asks for the flavor` | A new place in the code where the app does more when it has the services of Google. Do we want that? Then allow it in `FLAVOR_CHECKS`. If not, add it to `leave_out_parts` in `transform/apply.py`. Is it about notifications? Then add it to `set_up_push` |

   After a change, start again with `rm -rf work`: the layer only fits on the official source.

4. Push and open a pull request. When the build can't compile, an edit needs a change although its text still fits. When the emulator stops, look at the last picture in `screenshots`, at the bottom of the page of the run. When a notification does not arrive, the text of the run says how far it came: our push server, Google, or the app.
5. Merge. The run on `main` makes the app for your phone.

Only follow stable versions. Home Assistant makes a beta every week, the daily check skips those.

## How it works

| Part | What it does |
|---|---|
| `pins.json` | The official version, with the checksums of what we download, and our name, id and addresses |
| `google-services.json` | Our own Firebase project, the part of Google for notifications. It is not a secret: it is in every app, and its keys only work for getting a push token |
| `transform/fetch.py` | Gets the official source, and the translations that are only in the release |
| `transform/apply.py` | The edits: id, name, links, permissions, and the parts that we leave out |
| `transform/colors.py` | Our teal for every blue of Home Assistant |
| `transform/texts.py` | Our name in all languages |
| `images/` | Our logo in all places and sizes |
| `transform/gate.py` | Checks the source and the finished app, without knowing the edits. Only for colors it uses the same table, so it does not find a new shade of blue |
| `tests/e2e/` | Uses the app on an emulator with a real Power Pilot Core: first start, log in, dashboard, location, notifications, a phone without Google, settings, and a server that is gone. It saves every screen, and stops when one shows the old name |
| `ci/` | The daily check for a new version, and the scripts for the test key |

Some things keep the name Home Assistant on purpose, because servers and other apps depend on them: the names in the code, the name that the app uses to log in, `homeassistant://` and how it finds a server in the network. So the app also works with an official Home Assistant server.

The official app comes in two flavors: `full` uses the services of Google on the phone, and `minimal` is for a phone without Google. We build `full`, because that one can send the location. On a phone without Google, our app does what `minimal` does for notifications.

Notifications go this way, and never through the servers of Home Assistant:

```
Power Pilot at home  →  our push server  →  Google (Firebase)  →  the phone
```

- The push server is `power-pilot-push`. It keeps no texts. Each phone can get 500 notifications a day, and the app shows in its settings how many are left. Commands for the app don't count.
- Google can read the notification, like for all Android apps. To find the phone, Firebase gives the app an id and a push token. For that, Google gets the brand and model of the phone, the versions of Android and of the app, and the days on which the app ran. On a phone without Google, the app sends nothing of this. The app has no library of Google for statistics or crash reports, and the gate checks that.
- Without Google, or when somebody chooses "Always" at **Persistent connection**, the app keeps a connection to the server at home open. Then the notifications only use that one.

The test on the emulator sends about five notifications through the real push server and Google. So it needs the internet, and it fails when that server does not work. It can't show that the location also arrives while the app is closed, because an emulator only has a GPS. Try that on a real phone.

The emulator uses the version of Power Pilot Core in `VERSION` in [tests/e2e/server.py](tests/e2e/server.py). Raise it when customers get a newer one.

## Settings on GitHub

- **The test key.** Run `ci/make-test-key.sh` once on your computer. It makes the key in a folder outside this repository and shows the commands that give it to GitHub, in a place that only `main` can use. Keep the folder: with a lost key, everybody has to remove the app and install it again.
- Switch on issues, the daily check needs them.
- GitHub can warn that a Google API key is in `google-services.json`. Close that warning: everybody can find this key in the app.
- Keep the repository public. Then building is free, and the computer that builds has enough memory. Everybody with a GitHub account can download the app.

## Before it goes in the store

- [ ] **The final name and id.** In `pins.json`, make `test_id_suffix` and `test_name_suffix` empty. The id can never change after the first release. Firebase and the push server already know `be.powerlabs.powerpilot`.
- [ ] **A reason to exist.** Google refuses apps that do the same as another app in the store. Decide what makes ours different, for example: made for Power Pilot devices, with our own support.
- [x] **Notifications from outside.** They go through our own push server and our own Firebase project.
- [ ] **A new key, only for the store**, with a copy in a safe place. Never the test key.
- [ ] **A Google Play account for the company.** It needs a D-U-N-S number, and that can take 30 days.
- [ ] **Permissions.** Google wants a reason for each service that keeps running. For the location in the background it also wants a short video of somebody who turns it on in the app. Before the app asks for it, a text in the app must say that it also uses the location when it is closed. Ours does, see `location_sharing_content` in [transform/texts.json](transform/texts.json).
- [ ] **The form "Data safety".** Google asks there which data the app sends: the exact location, if somebody walks or drives, and what the phone knows about itself. Also the id that Firebase gives to the app on a phone, the brand and model of that phone, and the days on which the app ran. The text of a notification goes through our push server and Google.
- [ ] **Notifications of other apps.** Make `read_notifications` in `pins.json` `true`. The sensors and the command `command_media` of the official app then come back. Only for the app in the store: Google blocks it in an app from a website.
- [ ] **Pages of our own** for privacy and help. Now all links go to `site_url` in `pins.json`. The one about privacy has to say that Google can read the notifications.
- [ ] **A demo server** on the internet, with an account for the people at Google who review the app.
- [ ] **The other repositories.** The page to log in says "the Home Assistant Companion app for Android", and our Core and dashboard send people to the official app in the store.

Also without the store: from 2027, Google wants to know who makes an app before Android installs it. The same account covers that.
