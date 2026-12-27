# PrintHub native app (Android)

React Native with Expo. It talks to the same server as the website (`https://www.printhubug.com/api/v1`), so
accounts, orders, wallet and payments are shared.

## Get an APK (no computer needed)
1. Push the repo to GitHub as usual.
2. On GitHub open **Actions > Android app > Run workflow** and choose `apk`.
3. When it turns green, open the run and download **printhub-android-apk** under *Artifacts*. Unzip it, then install the `.apk`.
   (Android asks you to allow installing from this source once.)

The first build takes about 15 minutes. The APK is signed with a debug key, which is fine for testing and sharing.
Play Store needs your own upload key. That is a later step, see PROGRESS.md.

## Change the server address
`app.json` > `expo.extra.apiUrl`.

## What is inside
`src/api.js` API client with token and offline copies · `src/screens/*` every screen · `src/navigation.js` tabs and stacks ·
`src/push.js` notifications · `src/report.js` crash reports to Admin > Errors on the site.
