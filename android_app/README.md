# H5 Patient Companion — Android Studio App

Native Kotlin + Jetpack Compose Android client for the H5 Frontline Health-Worker Companion Patient–ASHA Communication Platform.

## Architecture

`Compose UI (AuthScreen / DashboardScreen)` → `PatientViewModel` → `CommunicationRepository` → `Room DB (AppDatabase)` / `Retrofit + OkHttp WebSocket` / `WorkManager (SyncWorker)`

- **Offline-first storage:** Outgoing messages receive a client-generated UUID and timestamp and are immediately stored in Room (`locally_saved` / `awaiting_sync`).
- **Automatic sync:** `ConnectivityObserver` + `SyncWorker` (WorkManager with `NetworkType.CONNECTED` and exponential backoff) batch-upload pending messages and pull deltas via `POST /api/sync`.
- **Security:** JWT bearer tokens are encrypted at rest with **Android Keystore AES-256-GCM** (`SecureSessionStore`).
- **Modular transport (`MessageTransport`):** Active `InternetTransport` (HTTPS + WebSocket) plus Phase 7 `BluetoothTransport` (Bridgeline encrypted packet envelope, TTL, HMAC, duplicate suppression; BLE radio marked inactive until physical multi-hop testing).

## 1. Starting the FastAPI Backend

From the repository root:

```bash
pip install -r FULL_CODE/requirements.txt
uvicorn FULL_CODE.backend.main:app --host 0.0.0.0 --port 8000
```

Default seeded accounts (local dev pin `1234`, configurable via `H5_DEV_DEFAULT_PIN`):
- ASHAs from `data/ashas.csv`: `ASHA-096P`, `ASHA-RRR5`, `ASHA-YFK5`, `ASHA-L9R8`, `ASHA-KQXR`
- Sample registered patients from `data/household_register.csv` (or register any new Patient ID directly in the app)

## 2. Opening & Building in Android Studio

1. Open **Android Studio** → **Open** → select the `android_app/` folder.
2. Wait for Gradle sync to complete (`compileSdk 35`, `minSdk 26`, Java 17).
3. Build from CLI if desired:
   ```bash
   cd android_app
   ./gradlew testDebugUnitTest assembleDebug
   ```

## 3. Configuring Backend URL

On the Android app's first screen (`Backend Server URL`), enter:
- **Android Emulator:** `http://10.0.2.2:8000` (default)
- **Physical Device via USB (`adb reverse`):**
  ```bash
  adb reverse tcp:8000 tcp:8000
  ```
  Then use `http://127.0.0.1:8000`.
- **Physical Device on Same Wi-Fi LAN:** `http://<YOUR_PC_LAN_IP>:8000`

## 4. Testing Offline Message Storage & Synchronisation

1. Sign in or register a Patient ID while connected.
2. Enable Airplane Mode (or stop the FastAPI server).
3. Observe the **OFFLINE** banner and send a message — it appears immediately in Room with status `Awaiting sync` (`Pending: 1`).
4. Disable Airplane Mode (or restart the FastAPI server).
5. Connectivity recovery triggers `SyncWorker` and `WebSocketManager`, syncing the queued message (`Pending: 0`), updating status to `Received by server`, and delivering any H5 AI response or ASHA reply.
