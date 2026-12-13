# apk-test-lab

A reusable, isolated lab for checking a third-party APK: fetch it, prove its fingerprint, then
install and open it on an emulator with ARM translation and record what happens.

Run it from **Actions -> apk-test -> Run workflow** with these inputs:

| input | meaning |
| --- | --- |
| `name` | short label, used for the file and the artifact name |
| `apk_url` | download URL |
| `referer` | page to open in the browser, and the Referer header to send |
| `expected_sha256` | the fingerprint the file must match |
| `expected_size` | size in bytes, `0` to skip the size check |
| `package_id` | package to launch, blank to read it from the apk |

What it does: tries a plain request, then any `.apk` link found in the returned page, then a real
headless browser that clicks the download control. If the fingerprint does not match, nothing is
installed and the run ends with a report instead of a failure. When it matches, it prints the
package details, the native ABIs, installs on an API 33 `google_apis_playstore` x86_64 emulator
(which carries ARM translation), opens the app, and prints the device ABI list, the native bridge,
the resumed activity, the visible text, the crash buffer and the logcat markers.

Rules for this repository, which is public:

1. Nothing from a run is uploaded here. The workflow does not upload artifacts, because anything
   uploaded to a public repository can be downloaded by anyone.
2. Any screenshot or dump that is actually needed is copied into the operator's own workspace and
   handed over directly, never published here.
3. An APK that carries personal data, a login, or private media is not run until the person who
   asked has agreed to it.
4. No session, cookie or login belonging to a real person is ever used against a third-party app.
