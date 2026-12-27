# Native app progress (read this first when continuing)

Rule: the owner works from Termux on a phone and has few tokens. Deliver numbered patch zips of changed files only
(paths relative to `~`, for example `print_hub/mobile/src/...`). Nothing can be run in the sandbox: syntax-check with
`tsc -p <scratchpad>/tsconfig-mobile.json | grep -v "TS2307\|TS7016\|TS2875"` and tell the owner it is untested.

## Done (patch 42)
- Backend: Expo push tokens + sender (`api/expo_push.py`), `/notifications/expo-token/`, `/app/version/`, `/auth/delete-account/`, migration 0012.
- App: sign in / register / forgot, home dashboard, print flow (documents, camera scans, scans to one PDF, passport photo,
  live price, stations, delivery, discount, referral bonus), pay (wallet with round-up, MTN/Airtel copy and paste SMS),
  orders list and detail (timeline, pickup QR, cancel, reorder, report a problem), wallet and top-up, notifications,
  referrals, Cares (read only, gifts open the website), track, profile, change password, delete account.
- Staff: print queue with status buttons, pickup QR scanner, payments approve/reject (admin).
- Offline: GET copies cached, offline banner, in-app update banner, crash reports.
- Build: `.github/workflows/android-apk.yml` (APK or AAB through GitHub Actions, no Expo account needed).

## Also done (patch 43)
- Telegram alerts: bot + webhook + station/admin groups + buttons (api/telegram.py, views_telegram.py, AdminTelegram.jsx, TelegramCard.jsx).

## Next
1. Test the first APK on a real phone and fix what breaks (owner reports).
2. Share-into-app (receive a file shared from another app) needs a native module such as expo-share-intent.
3. Offline queue for orders and payments (like the website's `pending.js`).
4. Language switch (English, Kiswahili, Luganda) using the website's translation tables.
5. Staff extras: finance summary, cash-up, issues, announcements.
6. Real signing key (GitHub secrets) + Play Store listing text + data safety answers.
7. Website `/privacy` page review (it is a draft written from what the app collects).
