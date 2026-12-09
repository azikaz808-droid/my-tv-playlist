# HANDOFF · «Мой ТВ бокс» · лаунчер 2.6.31

> Файл для следующего агента (и для себя после паузы). Здесь всё, что нужно, чтобы
> продолжить работу, не сломав уже работающую приставку.
> Последнее обновление: 2026-12-07, вечер (сборка 2.6.31 — вопрос с физической кнопкой
> пульта закрыт). Приставка у пользователя: **X96 M200A (Android 14)**.

---

## 0. Главное в двух абзацах

`D:\AI\DeepSeek\mytvbox` — «золотой образ»: один скрипт `deploy_new_box.py` разворачивает
новую приставку (9 APK, плитки, обои, Televizo, debloat, наш лаунчер как HOME). Лаунчер
живёт в отдельном репозитории `D:\AI\DeepSeek\mytvbox\launcher_repo`, текущая версия
**2.6.31** (versionCode 68), собирается локально без Android Studio (JDK/SDK лежат в
`.toolchain\`).

Работает: главный экран с тремя виджетами (погода/крипта/спорт), темы (9), карусели
Seena/ALPAC из системного Watch Next, YouTube-RSS, каналы Витрины, голос с экранной
кнопки, пульт с телефона через root. **Физическая кнопка микрофона на пульте (с 2.6.31)
отдана системному Google-ассистенту** — на прошивке X96 звук с пульта получает только
Google-сессия, наш поиск остался на экранной кнопке. История — раздел 8.1.

---

## 1. Что лежит в папке

```
D:\AI\DeepSeek\mytvbox\
├─ HANDOFF.md                  ← этот файл
├─ deploy_new_box.py           ← zero-touch развёртывание (753+ строк)
├─ apks\                       ← 13 файлов (см. ниже)
├─ wallpapers\                 ← 49 картинок для ТВ
├─ launcher_repo\              ← исходники лаунчера (git, отдельный репозиторий)
├─ _audit\                     ← мои рабочие скрипты (диагностика, push APK, тесты)
├─ .toolchain\                 ← JDK 17 + Android SDK (в .gitignore, на ТВ не копируется)
├─ .gradle-home\               ← кэш Gradle (в .gitignore)
├─ tools\                      ← вспомогательные python-скрипты
├─ deploy_report.json          ← отчёт последнего деплоя (откат debloat)
└─ deploy_new_box.log          ← лог последнего деплоя
```

`apks\`: `app-debug.apk` (наш лаунчер 2.6.22), `app-debug-2.6.13.apk`, `app-debug-2.6.12.apk`,
`app-debug-2.5.10.apk` (архив), `NoDpiTube.apk` (43 МБ, YouTube), `Seena.apk` (79 МБ),
`Alpac.apk`, `Телевизо`→`Televizo.apk`, `Витрина ТВ.apk`, `Файловый менеджер + .apk`,
`NetFix.apk` (ставится, не настраивается), `dddplaer.apk` (ставится, не на плитках),
`televizo.backup` (плейлист + «Избранное» + EPG).

---

## 2. Деплой новой приставки

### 2.1 USB (как в образе)

```powershell
cd D:\AI\DeepSeek\mytvbox
python deploy_new_box.py
```

Флаги: `--dry-run`, `--serial <serial>`, `--no-debloat`, `--skip-install`,
`--skip-televizo`, `--opacity 0.5`, `--restore deploy_report.json`.

Этапы (`stage_*` в `deploy_new_box.py`):

| # | Функция | Что делает |
|---|---|---|
| 1 | `stage_device` | проверка adb/root, артефакты, free space |
| 2 | `stage_install` | 9 APK через `adb install -r -d` (fallback `-d -r`) |
| 3 | `stage_verify_install` | проверка пакетов |
| 4 | `stage_debloat` | `pm uninstall --user 0` для магазинного софта (`REMOVE_USER`) + `pm disable-user` для `DEBLOAT_EXACT` |
| 5 | `stage_prefs` | плитки/виджеты через `run-as` + `launcher_ui.xml` (base64 в shell) |
| 6 | `stage_wallpapers` | push обоев + `su 0 chown -R <uid>:<uid>` |
| 7 | `stage_televizo` | backup в `/sdcard/Download/` + инструкция ручного восстановления |
| 8 | `stage_accessibility_on` | включает `RemoteInputService`, роль ASSISTANT, `settings secure assistant` |
| 9 | `stage_home` | `cmd package set-home-activity ru.azik.mytvlauncher/.MainActivity` |

### 2.2 Wi-Fi / Android TV (без USB-ADB)

```powershell
adb pair <ip>:<pair-port>      # код с экрана ТВ: Настройки → Отладка → Беспроводная отладка
adb connect <ip>:<port>
adb devices                    # должен появиться <ip>:<port>  device
python deploy_new_box.py --serial <ip>:<port>
```

**Важно:** беспроводной adb нестабилен, `adb push` больших APK часто обрывается
(`error: closed`). Рабочий рецепт — нарезка файла и склейка на устройстве:

```powershell
python _audit\push_apk.py launcher_repo\app\build\outputs\apk\debug\app-debug.apk mytv_v261
```

Скрипт режет APK по 2 МБ, кладёт в `/data/local/tmp/mytv_v261.partN`, склеивает
`cat`-ом, сверяет MD5 и делает `su 0 pm install -r -d`.

На X96 root есть всегда (`su 0 <cmd>`), проверено: `su -c` НЕ работает
(`su: invalid uid/gid '-c'`), нужен синтаксис `su 0 ...`.

---

## 3. Архитектура лаунчера (2.6.22)

Пакет: `ru.azik.mytvlauncher`, `compileSdk 34`, `minSdk 23`, `targetSdk 30`, Kotlin + Compose
(BOM 2024.06.00), JVM 17. Подпись — debug keystore (`keystore.jks`, alias `mytv`).

### 3.1 Карта файлов

```
app\src\main\java\ru\azik\mytvlauncher\
├─ MainActivity.kt            Activity + watchdog пульта, immersive, само-починка a11y
├─ AssistantActivity.kt       легаси 2.6.15–2.6.25 (роль ASSISTANT); с 2.6.31 не запускается (см. 8.1)
├─ data\
│   ├─ AppRepository.kt       список установленных приложений, имена/иконки
│   ├─ ChannelsProvider.kt    каналы Витрины ТВ (интент с channel_title), SmartTube, deep links
│   ├─ CryptoProvider.kt      CoinGecko: 17 монет, спарклайны, кэш 10 мин
│   ├─ MoviesProvider.kt      TMDB (now_playing/top_rated) → фолбэк TVMaze, кэш по kind
│   ├─ NetworkStatus.kt       Wi-Fi/Ethernet статус
│   ├─ ShellActions.kt        su 0 обёртки: keyevent, reboot, reboot -p
│   ├─ SportsProvider.kt      FotMob/Flashscore/IBU/FIS, кэш 10 мин, русские имена клубов
│   ├─ SystemActions.kt       «Все приложения», голосовой поиск
│   ├─ TilePrefs.kt           порядок/скрытые/extra плиток
│   ├─ TvListingsProvider.kt  Watch Next: preview_program через android.media.tv
│   ├─ VoiceButtonScript.kt   легаси: выкладывает assets/voice_button.sh (инъекция SEARCH); с 2.6.31 не используется
│   ├─ WallpaperProvider.kt   случайные обои из files/wallpapers
│   ├─ WeatherProvider.kt     Open-Meteo, Смоленск, 7 дней
│   └─ YouTubeProvider.kt     RSS канала → 3 видео
├─ remote\RemoteInputService.kt  AccessibilityService: D-pad/голос с телефона + перехват клавиш
├─ ui\                        HomeScreen (38 КБ!), Components, Icons, SettingsDialog,
│                             MediaWidgets, SportsWidget, CryptoWidget, WeatherWidget,
│                             VoiceOverlay, VoiceMenuDialog, TileMenuDialog, TileEditorDialog,
│                             AllAppsScreen, CoinIcons, YouTubeLogo, theme\Theme.kt
├─ voice\VoiceSearchController.kt  SpeechRecognizer + AudioRecord + аудио-фокус
└─ web\RemoteServer.kt        HTTP-пульт на :8080 (HTML/JS внутри)
```

### 3.2 Главный экран

- Часы 90sp + дата; справа 5 круглых/прямых кнопок: Микрофон, Wi-Fi/LAN, Настройки,
  Power (`su 0 reboot -p`), Reboot (`su 0 reboot`) — всё в стиле Liquid Glass
  (`GlassSurface`/`SquareChip`/`GlassCircle` в `Components.kt`).
- Ряд виджетов: до 3 штук из пула `WidgetCatalog` (`ui\HomeScreen.kt`): `weather`,
  `crypto`, `sport`, `youtube`, `movies_seena`, `movies_alpac`, `channels`. Выбор
  хранится в `launcher_ui.xml` (`widgets=weather|crypto|sport`), лимит 3.
- `widget_opacity` — 0.10…1.0, применяется контейнером `Box(cell.alpha())`;
  `icon_opacity` — 0.10…1.0, применяется к подложке И иконке/подписи плитки, а также
  ко всем верхним кнопкам и служебным плиткам «Трансляция»/«Все приложения».
- Плитки: `TileSize = 136.dp`, карусель `LazyRow` с `contentPadding = 28.dp`,
  фокус увеличивает на 5 %, рамка не клипается (padding на панели, а не на корне).
- Режим перемещения: long-press по плитке → меню («Переместить»/«Скрыть»/«Отмена»);
  в режиме перемещения фокус на оверлее, ← → двигают плитку на любое число позиций,
  Back сохраняет порядок в `launcher_tiles.xml`.
- Темы: 9 палитр в `ui\theme\Theme.kt` (`TvPalette` + `LocalTvPalette` + `MaterialTheme`):
  Тёмно-синяя (по умолчанию), Чёрная (OLED), Светлая, Светло-бежевая, Малиновая,
  Тёмно-коричневая, Неон, Изумруд, Графит. Хранится в `launcher_ui.xml`, ключ `theme`.
- Обои: `WallpaperProvider` + нейтральный scrim (`0x40/0x26/0x4D 000000`) — цвет темы
  обои НЕ тонирует.

### 3.3 Пульт с телефона

`web\RemoteServer.kt` слушает `:8080`: `/`, `/status`, `/key?c=`, `/tap?x&y`, `/swipe`,
`/cursor`, `/voice`, `/home`, `/back`, `/vol`. Навигация идёт `ShellActions.keyEvent()`
= `su 0 input keyevent <code>` (работает в чужих приложениях), фолбэк — `input keyevent`.
Проверка: `curl http://<ip>:8080/status` → `{"ok":true,...}`.

### 3.4 Голос

С 2.6.31 это два независимых пути:

- **Физическая кнопка пульта** (`KEYCODE_VOICE_ASSIST 231`, scan 582). `remote\RemoteInputService.kt`
  в `onKeyEvent()` её больше НЕ перехватывает: пишет `KeyCapture: voice key 231 → system
  assistant (pass through)` и возвращает `super.onKeyEvent(event)` → событие доходит до
  системы → открывается **Google Ассистент** (`katniss_interactor_VoicePlateActivity`,
  `KatnissVoiceInteractionService`). На X96 звук с пульта получает только Google-сессия,
  сторонним приложениям HAL отдаёт нули (проверено 2.6.26–2.6.30, см. 8.1).
- **Экранная кнопка** (чип микрофона, первый в верхнем ряду иконок): `beginVoice(false)` →
  `VoiceSearchController.start()`: аудио-фокус `AUDIOFOCUS_GAIN_TRANSIENT_EXCLUSIVE`,
  `MODE_IN_COMMUNICATION`, прогрев `AudioRecord` (VOICE_RECOGNITION, 16 кГц,
  `setPreferredDevice(BUILTIN_MIC)`) до первого ненулевого буфера (≤500 мс), затем
  `SpeechRecognizer` (`EXTRA_AUDIO_SOURCE = VOICE_RECOGNITION`, ru-RU), таймауты тишины
  2500/2500/800 мс, до 3 автоповторов. Логи: `beginVoice remote=false`, `mic warmup reads=..
  gotAudio=..`, `readyForSpeech in Nms`.
- `ui\VoiceOverlay.kt` — свой полупрозрачный оверлей («Слушаю…», «Не расслышал…»), без выброса в Google.
- После распознавания `VoiceMenuDialog`: «YouTube (NoDpiTube)» / «Seena» / «Alpac».
- `AssistantActivity` (инъекция `KEYCODE_SEARCH`) — легаси 2.6.15–2.6.25, больше не запускается;
  файл оставлен как заготовка, если когда-нибудь захочется вернуть перехват.

---

## 4. Репозитории и сборка

| Репозиторий | URL | Назначение |
|---|---|---|
| launcher | https://github.com/azikaz808-droid/my-tv-launcher.git | исходники лаунчера |
| образ | https://github.com/azikaz808-droid/my-tv-playlist.git | deploy, HANDOFF, apks, обои |

Локальные ветки: `main`. `git push` на этой машине НЕ работает
(`schannel: AcquireCredentialsHandle failed: SEC_E_NO_CREDENTIALS`) — нужен GitHub-токен
или вход в браузере; коммиты делаются локально.

### 4.1 Сборка без Android Studio

```powershell
$env:JAVA_HOME        = "D:\AI\DeepSeek\mytvbox\.toolchain\jdk"
$env:ANDROID_HOME     = "D:\AI\DeepSeek\mytvbox\.toolchain\sdk"
$env:GRADLE_USER_HOME = "D:\AI\DeepSeek\mytvbox\.gradle-home"
cd D:\AI\DeepSeek\mytvbox\launcher_repo
cmd /c "gradlew.bat --no-daemon --console=plain assembleDebug"
# APK: launcher_repo\app\build\outputs\apk\debug\app-debug.apk
```

`local.properties` (в .gitignore):
`sdk.dir=D\:\\AI\\DeepSeek\\mytvbox\\.toolchain\\sdk`.

Версия задаётся в `app\build.gradle.kts`: `versionCode` + `versionName`. Не забыть
оба поля и скопировать APK в `..\apks\app-debug.apk` для деплой-скрипта.

### 4.2 Окружение этой машины (грабли)

- `pwsh` в PATH НЕТ — есть только Windows PowerShell 5.1, скрипты запускать
  `powershell -NoProfile -ExecutionPolicy Bypass -File ...`.
- Файлы `.kt` с кириллицей НЕ сохранять через `Set-Content`/`WriteAllText` из PowerShell —
  получается двойное перекодирование (мохнатый текст). Только инструменты write/edit.
- `Expand-Archive` ломает структуру SDK-архивов (теряет `bin`) — распаковывать python-ом.
- В `build.gradle.kts` комментарии УЖЕ в мохнатой кодировке — не «исправлять» их.

---

## 5. Находки и фиксы (что реально спасло проекты)

### 5.1 Watch Next / системные подборки (Android TV)

Seena и Alpac публикуют ленты в `content://android.media.tv/preview_program`:

```bash
su 0 content query --uri content://android.media.tv/preview_program
# cc.alcopa.tv: title=«Мстители: Доктор Дум», intent_uri=alpac://title/movie/1003596, poster_art_uri=…
# com.seena.app: title=«Галеристка», intent_uri=seena://movie/1379537/movie
```

- Право `android.permission.READ_TV_LISTINGS` — **dangerous**, запрашивается в
  `MainActivity.onCreate` (строкой, `Manifest.permission.READ_TV_LISTINGS` не резолвится
  при compileSdk 34) + в манифесте.
- `TvProvider` не принимает selection (`SecurityException: Selection not allowed`) —
  фильтр по `COLUMN_PACKAGE_NAME` делать на клиенте (`TvListingsProvider`).
- Запуск: `Intent.parseUri(intent_uri, 0)` + `setPackage` → у Seena открывается карточка,
  у Alpac `DetailsActivity`. Проверено на устройстве.
- Карусели в `ui\MediaWidgets.kt` (`MoviesWidget`): LazyRow, 10 постеров, scale 1.06,
  яркая рамка по accent, рейтинг ★, scrim снизу для читаемости.

### 5.2 Android 14: обои не видны приложению

`adb push` кладёт файлы как `shell:shell`, каталог `.../files/wallpapers` имеет
`drwxrws--- ext_data_rw` → uid приложения (10113) не читает каталог, `listFiles()` пуст.
Лечение:

```bash
su 0 chown -R 10113:10113 /sdcard/Android/data/ru.azik.mytvlauncher/files/wallpapers
am force-stop ru.azik.mytvlauncher
```

`deploy_new_box.py` берёт uid динамически (`su 0 stat -c %u <dir>`) и делает chown сам.
Признак проблемы: в `shared_prefs` нет `wallpaper_prefs.xml`.

### 5.3 Televizo на Android 14

Внутренний путь («Загрузить данные приложения» → файловый пикер) не работает: DocumentsUI
подменён заглушкой `com.android.tv.frameworkpackagestubs/.Stubs$DocumentsStub`, а PhotoPicker
падает (`Theme.AppCompat`). Рабочий способ:

1. `televizo.backup` положить в `/sdcard/Download/`;
2. открыть «Файловый менеджер +» (`MANAGE_EXTERNAL_STORAGE` через
   `cmd appops set com.alphainventor.filemanager MANAGE_EXTERNAL_STORAGE allow`);
3. Загрузки → файл → «Открыть как» → **«Текст»** → «Televizo» (в chooser он появляется
   только при MIME `text/plain`; первый тап фокусирует, второй запускает);
4. подтвердить «Восстановить резервную копию?» → «Да» (кнопка «Да» = bounds [972,541][1281,630]).

Признак успеха: `mmkv/Favourites` 4096 → ~65536 байт, `mmkv.default` → ~32768,
в приложении возвращается «Избранное».

### 5.4 Аудио-фокус для распознавания

Без `android.permission.MODIFY_AUDIO_SETTINGS` `setMode(MODE_IN_COMMUNICATION)` молча
падает: `AudioService: Audio Settings Permission Denial: setMode()`. После добавления права
и `AUDIOFOCUS_GAIN_TRANSIENT_EXCLUSIVE` в логе: `audioFocus granted=true mode=3`,
затем `starting listening client(TNG_TRANSCRIPTION)`.

### 5.5 Перехват клавиш: AccessibilityService + инъекция

- Служба `remote\RemoteInputService.kt`, `canRequestFilterKeyEvents="true"`,
  `onKeyEvent` логирует `KeyCapture: KeyCode: N scan=M`.
- **С 2.6.31 голосовые коды не перехватываются**: `SEARCH/ASSIST/VOICE_ASSIST/HEADSETHOOK`
  пишутся в лог (`voice key N → system assistant (pass through)`) и уходят системе
  (`super.onKeyEvent`) — кнопка пульта открывает Google Ассистент. Остальные клавиши
  просто логируются.
- **Роль ассистента — у Google (katniss)**: `cmd role get-role-holders android.app.role.ASSISTANT`
  → `com.google.android.katniss`. Лаунчер роль не держит, `AssistantActivity` не запускается.
- Обновление APK СБРАСЫВАЕТ включённую службу доступности → `MainActivity.ensureAccessibilityService()`
  сам включает её через root (лог `AccessibilityFix … fixed=true`); то же делает
  `stage_accessibility_on` в deploy-скрипте.
- `adb shell input keyevent 231/219` до приложения НЕ доходит: их забирает
  `PhoneWindowManager` как глобальный ассистент (после установки 2.6.31 это и нужно: открывается Google).
- Легаси 2.6.15–2.6.25: `voice_button.sh` + инъекция `KEYCODE_SEARCH` +
  `AssistantActivity` — больше не используются, но файлы остались в `files/` на приставке.
- Настоящие события (не инъекция) проверять `sendevent /dev/input/event1`: raw 217 → KeyCode 84,
  raw 231 → KeyCode 5, raw 631 → KeyCode 20. Реальное нажатие кнопки микрофона пульта
  (`Vendor_0001_Product_0001.kl`: `key 217 SEARCH`, `key 231 CALL`) приходит как
  `KeyCapture: KeyCode: 231 scan=582 device=10`.

### 5.6 Источники данных виджетов

| Виджет | Источник | Ключ | Особенности |
|---|---|---|---|
| Крипта | CoinGecko `/coins/markets` | — | 17 монет, sparkline 7д, кэш 10 мин |
| Погода | Open-Meteo | — | Смоленск (54.7818/32.0401), 7 дней, МСК |
| Футбол топ-5 | football-data.org v4 | `fd_token` в `sports_prefs` | 10 зап./мин, `X-Auth-Token`; РПЛ там нет |
| Футбол РПЛ | Flashscore `f_1_0_3` | — | заголовок `x-fsign: SW9D1eZo`, фильтр `RUSSIA:*` |
| Биатлон | `biathlonresults.com/modules/sportapi/` | `apikey: 88a3ac6f-…-f77e73875` | сезон `2627` = 26/27, Level=1 |
| Лыжи | `api.fis-ski.com/data-feeds/calendar?date=` | — | ZIP, `A_racecc.csv`, фильтр `Catcode == "WC"`; время в календаре — только дата, поэтому `timeKnown=false` |
| Seena/ALPAC | Watch Next → TMDB → TVMaze | `tmdb_token` (пусто = TVMaze) | разные подборки: now/top |
| YouTube | RSS `feeds/videos.xml?channel_id=` | `yt_channel` | 3 видео, клик → `youtube://play?v=` в NoDpiTube |
| Витрина | интент с `channel_title` | — | логотипы в `res/drawable-nodpi/tv_*.png` |

FotMob (`www.fotmob.com/api/data/matches?date=`) требует подписанный `x-mas`
(SHA-256 от `{url, code, foo, buildTime}` + секрет из бандла); 20261205 отдал 200, но
20261206 — 401, поэтому оставлен только как эксперимент в коде.

---

## 6. Проверки после установки (без скриншотов!)

Пользователь смотрит телевизор сам — **скриншоты не делать и в чат не присылать**.
Достаточно логов:

```bash
adb -s <serial> shell dumpsys package ru.azik.mytvlauncher | grep versionName
adb -s <serial> shell dumpsys activity activities | grep -m1 topResumedActivity
adb -s <serial> shell logcat -d | grep -E "FATAL|VoiceSearch|KeyDiag|SportsProvider"
curl http://<ip>:8080/status
adb -s <serial> shell dumpsys accessibility | grep -m1 "Bound services"
```

Тесты голоса (2.6.31): кнопку пульта проверять реальным нажатием — должен открыться Google
Ассистент (`katniss_interactor_VoicePlateActivity`); наш поиск — `input tap` по чипу микрофона
(первая иконка верхнего ряда, bounds `[1326,18][1422,114]`) → `beginVoice remote=false`.
`input keyevent 231` до лаунчера не доходит (его забирает система — так и задумано),
`input keyevent 84` по-прежнему доставляется как `device=-1`.

---

## 7. Что сделано по версиям (кратко)

| Версия | Ключевое |
|---|---|
| 2.5.10 | базовая, плитки/виджеты/пульт через `su -c` |
| 2.6.0 | 3 виджета, спорт-тикер, Liquid Glass Power/Reboot, пульт через `su 0` |
| 2.6.1 | темы (6), бесшовный тикер, immersive |
| 2.6.2 | 9 тем, гибридные источники (Flashscore/IBU/FIS/FotMob) |
| 2.6.3–2.6.5 | токен football-data, иконка Reboot, бежевая тема, виджет-менеджер, прозрачность иконок |
| 2.6.6–2.6.9 | контентные виджеты (Seena/ALPAC/Витрина), SmartTube, Watch Next карусели, аудио-фокус |
| 2.6.10–2.6.14 | роль ASSISTANT, warm-up микрофона, само-починка a11y, деплой-скрипт |
| 2.6.15–2.6.22 | борьба за микрофон с кнопки пульта: задержки 900 мс, удержание `AudioRecord`, 3 автоповтора, `voice_button.sh` + инъекция SEARCH |
| 2.6.23–2.6.25 | диагностика маршрута (`AudioRouteDiag`), прогрев на каждый запуск, кнопка → intent вместо инъекции |
| 2.6.26–2.6.30 | эксперименты: режим связи до прогрева, фикс «убийцы» микрофона по таймеру, свой монитор входа, wake через `MIC` — звук с кнопки не воспроизводится |
| **2.6.31** | кнопка пульта отдана Google-ассистенту (`pass through`), наш поиск — только с экрана; диагностика выключена |

---

## 8. ТЕКУЩИЕ ПРОБЛЕМЫ / ЧТО НЕ ДОДЕЛАНО

### 8.1 Физическая кнопка пульта — РЕШЕНО в 2.6.31 (кнопка отдана Google)

**Решение (подтверждено пользователем 2026-12-07, сборка 2.6.31):**
- физическая кнопка пульта → **системный Google Ассистент** (он слышит; `pass through` из `RemoteInputService`);
- **наш** голосовой поиск → только по экранной кнопке микрофона (работает с первого раза);
- `com.google.android.katniss` включён, роль ASSISTANT у него же; наш APK роль не держит и
  больше не поднимает `AssistantActivity` по кнопке.

Ниже — история расследования 2.6.15–2.6.30, чтобы не ходить по второму кругу.

**Симптом.** Нажимаем кнопку микрофона на пульте → открывается наш оверлей «Слушаю…»,
но распознавание получает тишину: `ERROR_NO_MATCH` (7) на всех попытках. С экранной
кнопки микрофона всё работает с первого раза.

**Что дополнительно проверено в 2.6.23–2.6.30 (и не помогло):**

| Проверка | Результат |
|---|---|
| `AudioRouteDiag`: входы и `setPreferredDevice` | вход один — `BUILTIN_MIC id=17 @:bottom`; маршрут и так `15/17`, подмена ничего не меняет |
| пробы матрицы на экранном пути (`mode=0`) | речь слышна: MIC 20551, VOICE_RECOGNITION 25395, DEFAULT 21910, CAMCORDER 7070 (rms) |
| пробы матрицы на пути кнопки (`mode=3`) | все нули |
| прогрев на каждый запуск (2.6.24) | на кнопке `gotAudio=false`, на экране `gotAudio=true` |
| собственный `AudioRecord`, чтение всё время удержания (2.6.29) | `held rms=0` все 20+ с |
| пробуждение источником `MIC` (2.6.30) | `wake src=MIC nonzero=0`, далее снова `error=7` |

Вывод подтверждён: на X96 вход с пульта активен только в системной Google-сессии,
сторонним клиентам HAL отдаёт нули. Маршрут и тайминги тут не при чём.

**Что проверено (2.6.15–2.6.22) и не помогло:**

| Гипотеза | Что делали | Результат |
|---|---|---|
| Мало времени на переключение аудио-тракта | задержки 400 → 900 → 2600 мс (`AssistantActivity` 900 + `voice_button.sh` 800 + launch 900) | без изменений |
| Микрофон закрыт на момент `startListening` | `MODE_IN_COMMUNICATION` до/после, warm-up `AudioRecord` до 500 мс | `mic warmup reads=3 gotAudio=false` |
| Вход засыпает, если отпустить | свой `AudioRecord` держим ВСЮ сессию (не отпускаем на `onReadyForSpeech`) | тишина |
| Одна попытка «глохнет» | до 3 автоповторов в одном нажатии | все 3 — тишина |
| Google разбудит микрофон | `SearchActivityTrampoline` + через 800 мс инъекция | Google забирает фокус `VoiceInteractionService`, наша инъекция до лаунчера НЕ доходит |
| Может, katniss выключен | выключили/включили `com.google.android.katniss` | не влияет на кнопку |

Вывод: прошивка X96 отдаёт аудио с пульта только внутри собственной Google-сессии
(`KatnissVoiceInteractionService`). Как только микрофон открывает стороннее приложение
по кнопке — HAL отдаёт нули.

**Текущее состояние на приставке (рабочая конфигурация, 2.6.31):**
- `com.google.android.katniss` включён;
- роль ASSISTANT у Google: `cmd role get-role-holders android.app.role.ASSISTANT` →
  `com.google.android.katniss`; `settings secure assistant` =
  `com.google.android.katniss/.search.serviceapi.KatnissVoiceInteractionService`;
- физическая кнопка (231/scan 582) открывает Google Ассистент (он слышит), голосовой поиск
  лаунчера — экранной кнопкой;
- наш лаунчер по кнопке больше ничего не перехватывает: `RemoteInputService` голосовые
  клавиши пропускает (`pass through`).

**Варианты на будущее (если когда-нибудь захочется наш поиск и с пульта):**

1. ~~Проверить HAL-маршрут/`setPreferredDevice`~~ — проверено в 2.6.23, маршрут уже
   `BUILTIN_MIC`, звук не появляется.
2. **Свой `AudioRecord` + STT** (Vosk офлайн / Yandex SpeechKit): обходит `SpeechRecognizer`,
   но сначала надо понять, почему даже собственный клиент на пути кнопки получает нули
   (2.6.29–2.6.30) — вероятно, вход активен только в системном voice-interaction сеансе.
3. **`/dev/input` через root (`getevent`)** — даст событие кнопки, но не звук; как триггер
   уже не нужен.
4. **`deploy_new_box.py`**: отдельный флаг «кнопка → Google» не нужен — это состояние
   системы по умолчанию (katniss + роль ASSISTANT), наш APK его не ломает.
5. **Смириться** — то, что сделано в 2.6.31: кнопка пульта → Google Ассистент,
   экранная кнопка → наш поиск. Работоспособно и понятно пользователю.

Логи для проверки (2.6.31):

```bash
adb -s <serial> logcat -c
# кнопка пульта → должен открыться Google Ассистент
adb -s <serial> logcat -d | grep -E "KeyCapture|katniss_interactor|RecognitionState"
# экранная кнопка (чип микрофона) → наш поиск
adb -s <serial> logcat -d | grep -E "beginVoice|mic warmup|readyForSpeech|retry after error"
```

Ожидаемо на кнопку: `KeyCapture: voice key 231 → system assistant (pass through)` →
`katniss_interactor_VoicePlateActivity … onLayoutChange` → `RecognitionStateChanged : state[STARTED]`.
Ожидаемо на экран: `beginVoice remote=false` → `warmup preferredSet=true routed=15/17` →
`mic warmup reads=.. gotAudio=true` → `audioFocus granted=true` → `readyForSpeech in Nms` →
`onResults withSpeech: true` и beep `/raw/success`.

### 8.2 Мелочи, которые стоит доделать

- В `ui\theme\Theme.kt` и `Components.kt` часть старых комментариев в мохнатой кодировке —
  читаемость страдает, но на работу не влияет.
- `deploy_new_box.py` специально ничего для кнопки не делает: «кнопка → Google Ассистент»
  — состояние системы по умолчанию (katniss + роль ASSISTANT), наш APK его не меняет.
- В `SportsProvider` FotMob-ветка оставлена как эксперимент (401 на новые даты) — можно
  удалить или включить при появлении стабильного токена.
- Виджет YouTube зависит от `yt_channel` в настройках (по умолчанию канал Google);
  для конкретного канала пользователь меняет ID в настройках.

---

## 9. Инструкция следующему агенту (как не сломать)

1. **Сначала прочитай этот файл и `git log`** в обоих репозиториях. Не начинай с правок.
2. **Скриншоты ТВ не делать.** Пользователь видит экран сам. Проверяй логами
   (`logcat`, `dumpsys`, `uiautomator dump` при необходимости — только текстом).
3. **Не трогай рабочие части без причины:** главный экран (`HomeScreen.kt` 39 КБ),
   темы, плитки, камертоны источников (`SportsProvider`, `WeatherProvider`, `CryptoProvider`).
   Любая правка — минимальная и точечная, сборка после каждой пачки.
4. **Порядок изменения:** правишь файл → `gradlew assembleDebug` → `_audit\push_apk.py` →
   `am force-stop` + запуск → `logcat` без `FATAL`. Только потом следующий шаг.
5. **Коммит — после проверки.** Явные пути файлов (`git add app/...`), сообщение по делу;
   `git --no-pager log --oneline -3` после. `git push` не работает без токена — оставить
   пользователю команду.
6. **Перед коммитом** убедись, что `versionCode`/`versionName` подняты и APK скопирован
   в `..\apks\app-debug.apk`.
7. **Если что-то сломалось на устройстве** — есть откат: `pm enable` для пакетов из
   `deploy_report.json`, `adb install -r` архивного APK (`apks\app-debug-2.6.13.apk`,
   `app-debug-2.5.10.apk`), тема возвращается командами `su 0 sed` по `launcher_ui.xml`
   (см. `_audit\reset_floats.sh`).
8. **База для теста голоса:** `_audit\setpref.sh` (включить виджеты), `_audit\push_apk.py`
   (нарезка APK), `_audit\set_theme.sh` (переключить тему), `_audit\debloat_x96.py`
   (отключение лишнего), `_audit\find_logos.py` (поиск логотипов).
9. **Проверь после установки:** `topResumedActivity=ru.azik.mytvlauncher/.MainActivity`,
   `FATAL EXCEPTION` = 0, `Bound services` для a11y (если работаешь с кнопкой).
10. **Не отключай** `com.google.android.katniss` — на этой приставке он нужен для
    голосового тракта и для физической кнопки.

---

## 10. Быстрый троблшутинг

| Симптом | Причина/лечение |
|---|---|
| `more than one device` | `--serial` или `adb -s`; лишний TLS-транспорт отключать `adb disconnect` |
| `adb push` рвётся | `_audit\push_apk.py` (нарезка + `cat` + `pm install`) |
| Плитки/тема не применились | `run-as` работает только на debug-APK; проверь `launcher_ui.xml` |
| Обои пропали | нет `wallpaper_prefs.xml` → chown (5.2) |
| Пульт с телефона молчит | `curl :8080/status`; watchdog `ensureRunning()` перезапускает сервер каждые 15 с |
| Кнопка пульта не открывает Google | katniss выключен или роль ASSISTANT увели → `cmd role add-role-holder android.app.role.ASSISTANT com.google.android.katniss`, `settings put secure assistant com.google.android.katniss/.search.serviceapi.KatnissVoiceInteractionService` |
| Наш поиск молчит с экрана | чип микрофона → `beginVoice remote=false`; проверь `mic warmup reads=… gotAudio=…`, разрешение RECORD_AUDIO, `katniss` включён |
| Виджет Спорт пуст | `sports_prefs.xml` пуст → нет сети/токена; кэш живёт 10 мин |

---

## 11. Полезные команды

```bash
# устройство
adb mdns services
adb connect 192.168.1.187:5555

# состояние
adb shell dumpsys package ru.azik.mytvlauncher | grep versionName
adb shell dumpsys accessibility | grep -m1 "Bound services"
adb shell settings get secure enabled_accessibility_services
adb shell cmd role get-role-holders android.app.role.ASSISTANT

# вернуть наши плитки по умолчанию
adb shell "su 0 sh /data/local/tmp/setpref.sh widgets 'weather|crypto|sport'"

# чистка после тестов
adb shell rm -f /data/local/tmp/mytv*.apk /data/local/tmp/mytv.part*
```

---

## 12. Пожелание

Приставка рабочая: Google Ассистент на кнопке пульта, наш лаунчер на экране (сборка 2.6.31
установлена и проверена пользователем 2026-12-07). Правки в `launcher_repo` готовы к коммиту —
делать только после явного «ок» пользователя. Дальше — только аккуратно: сначала логи,
потом одна правка, потом сборка и проверка. 🌙

## 13. Версия 3.1 — Google Streamer, Android 14 (08.12.2026)

Что поменялось:
- **Адаптивность (`ui/TvDensity.kt`, `TvAdaptive`)**: плотность подменяется так, чтобы логическая ширина всегда была 1280 dp. На Streamer поверхность 1920×1080 при density 320 dpi (960 dp) → принудительно 1280 dp (density 1.5), как на Tanix (1080p/240 dpi). Плитки/виджеты/шрифты (sp) масштабируются вместе.
- **HOME на Android 14**: манифест уже содержит HOME-фильтр; добавлен `priority=1000`, но Android 14 на Google TV игнорирует priority и держит `com.google.android.apps.tv.launcherx` (её фильтр priority=2). `cmd package set-home-activity` пишет Success, но резолв не меняется; отключение launcherx уводит HOME в `setupwraith`, а не в нас. Поэтому при запуске лаунчер показывает диалог «Сделать „Мой ТВ“ домашним экраном?» (`HomeRole.request`: RoleManager → настройки Home). В `deploy_new_box.py` `stage_home` пробует role + set-home-activity и печатает ручную инструкцию; `stage_permissions` выдаёт RECORD_AUDIO.
- **Power/Reboot**: `ShellActions.hasRoot` (su + `id`, таймаут 2 с) кэшируется; без root кнопки питания/перезагрузки на экране не показываются (на Streamer root нет).
- **Служба доступности**: на Android 14 `settings put secure enabled_accessibility_services …` работает из shell без root; `deploy` делает это. `MainActivity` больше не пытается «самолечиться» без root (раньше `su`-команда тихо падала). Захват ленты NoDpiTube проверен: события приходят, парсер понимает формат Streamer («FastGoodCuisine   4,5 млн   9 мес. назад»).
- **Виджет YouTube**: карточки без сети показывают нейтральную заглушку (тёмная плитка + ▶ и номер), а не красные буквы; обложки подтягиваются с i.ytimg.com через `YouTubeResolver` (innertube, таймауты 2.5/3.5 с, прокси NoDpiTube 127.0.0.1:8881 как запасной путь). **На Streamer без DPI-bypass (VPN/ByeByeDPI) запросы к youtube.com/i.ytimg.com и TMDB режутся провайдером** — тогда виджет честно пишет «Нет данных — проверьте сеть», как и фильмы.
- Версия: versionCode 73 / versionName 3.1. APK: `apks/app-3.1.apk` (MD5 7E7CD894975220467102FC51FC4B338A).

## 14. Версия 3.2 — HOME-перехват, баннеры фильмов, микрофон (08.12.2026)

- **HOME на Google TV**: система не даёт сменить лаунчер ни role, ни set-home-activity. Перехватываем дома сами: RemoteInputService (a11y) получает KEYCODE_HOME в onKeyEvent и, главное, видит появление в фокусе com.google.android.apps.tv.launcherx/com.google.android.tvlauncher/setupwraith по TYPE_WINDOW_STATE_CHANGED — и сразу поднимает наш MainActivity (ringLauncherToFront, cooldown 1.2 с, не трогает выключенный экран). MainActivity: excludeFromRecents=true, lwaysRetainTaskState=true. Диалог «Сделать домашним» показывается один раз и запоминается в launcher_ui → home_prompt_shown.
- **Seena/Alpac**: если Watch Next пуст, MoviesWidget рисует баннер EmptyAppBanner «Открыть Seena/ALPAC» (градиент, ▶, подпись), клик открывает само приложение; каталог TMDB/TVMaze обновляется каждые 10 минут (VPN/сеть поднимаются позже). На Streamer с VPN Watch Next уже отдаёт реальные карточки («Мстители: Доктор Дум», «Дюна: Часть третья» и т.п.).
- **Микрофон на Streamer**: в VoiceSearchController.start() перед стартом отменяется прошлая сессия (cancel, 
eleaseHeldRecord, bandonAudioFocus); фокус AUDIOFOCUS_GAIN_TRANSIENT_EXCLUSIVE и MODE_IN_COMMUNICATION берутся ДО прогрева; 
eleaseAssistantMic() best-effort убивает фоновые процессы com.google.android.katniss и googlequicksearchbox (KILL_BACKGROUND_PROCESSES, root не нужен), прогрев до 1.2 с.
- Версия: versionCode 74 / versionName 3.2. APK: pks/app-3.2.apk (MD5 F5A12435492802EBEE61955106BF699F).
- Важно: после db install -r включить службу доступности заново — settings put secure enabled_accessibility_services ru.azik.mytvlauncher/ru.azik.mytvlauncher.remote.RemoteInputService и ccessibility_enabled 1 (иначе HOME-перехват и лента YouTube не работают).

## 15. Версия 3.3 — виджет «Новости» (08.12.2026)

- **Источники RSS**: Meduza (`https://meduza.io/rss/all`), Novaya Gazeta Europe (`https://novayagazeta.eu/feed/rss`), BBC Russian (`https://feeds.bbci.co.uk/russian/rss.xml`), The Guardian World (`https://www.theguardian.com/world/rss`). В настройках лаунчера — раздел «Новости — RSS-источники» с тумблерами (минимум один включён).
- **`data/NewsProvider.kt`**: разбор `XmlPullParser` (RSS 2.0 + Atom), заголовок/издание/ссылка/картинка/время; картинки — `enclosure`, `media:content`, `media:thumbnail`, а если нет — `<img src>` из `description`. Важно: парсер не namespace-aware, поэтому теги сравниваются по локальному имени (`parser.name.substringAfter(':')`), иначе `media:content` не находится. Слияние всех лент, дедуп по ссылке, сортировка по дате, кэш 60 новостей в SharedPreferences (`news_prefs`), TTL 30 минут.
- **`ui/MediaWidgets.kt` → `NewsWidget`**: LazyRow до 7 карточек; картинка фоном под градиентом снизу, без картинки — градиент темы + иконка газеты (`LauncherIcons.Newspaper`); заголовок 3 строки, подпись «Издание · 2 ч назад»; фокус D-pad — scale 1.05, рамка accent и тень (Liquid Glass). Клик открывает статью.
- **Браузера на Streamer нет**: `ACTION_VIEW` резолвится в `com.android.tv.frameworkpackagestubs/.Stubs$BrowserStub`. Поэтому `openNewsArticle()` сначала проверяет реальный браузер (`resolveActivity` + `<queries>` в манифесте), а если его нет — открывает `ArticleActivity` (WebView, тёмный фон, заголовок/источник, «Назад — закрыть»).
- **Лаунчер**: каталог виджетов + «news» первым, включён по умолчанию (versionCode 75); для существующих установок одноразовая миграция вставляет «Новости» в начало списка (флаг `widgets_news_migrated`). Фоновое обновление — при старте/возврате и далее каждые 30 минут (`LaunchedEffect(prefs.widgets, prefs.newsSources)`).
- Проверено на Streamer: 4 ленты дают 30/100/40/45 новостей → merged 60; карточки с обложками (i.guim.co.uk, meduza.io) и подписями; клик открывает встроенную читалку, «Назад» возвращает на рабочий стол; FATAL нет.
- Версия: versionCode 75 / versionName 3.3. APK: `apks/app-3.3.apk`.

## 16. Версия 3.3.1 — закрепление HOME после обновления APK (08.12.2026)

- **Симптом**: после `adb install -r apks/app-3.3.apk` Google Streamer (Android 14) перестал открывать наш лаунчер по HOME, хотя приложение работало из `am start`. Причина не в краше: при обновлении пакета система снимает флаг службы доступности (`enabled_accessibility_services` = `null`), а вместе с ним умирает HOME-перехват из 3.2 (роль HOME на Google TV системе не отдаёт — она остаётся у `com.google.android.apps.tv.launcherx`).
- **`deploy_new_box.py`**: добавлен шаг `[9.5/9] stage_home_final` — выполняется в самом конце, после установки всех APK и разрешений:
  - `cmd role add-role-holder android.app.role.HOME ru.azik.mytvlauncher`;
  - `cmd package set-home-activity --user 0 ru.azik.mytvlauncher/.MainActivity` (и без `--user 0`, и `pm set-home-activity` как запасные);
  - до трёх попыток с паузой 2 с и проверкой `resolve-activity -a MAIN -c HOME`;
  - затем перепроверка службы доступности: если выключена — `settings put secure enabled_accessibility_services ru.azik.mytvlauncher/ru.azik.mytvlauncher.remote.RemoteInputService` и `accessibility_enabled 1`, лог `[9.5/9] служба доступности: …`;
  - при неудаче печатает ручную инструкцию и добавляет её в `manual_steps` отчёта (`deploy_report.json`).
- **Честная оговорка**: на Google Streamer команды `role add-role-holder` и `set-home-activity` отвечают `Success`, но `resolve-activity` продолжает возвращать `launcherx` (`isDefault=true`). Рабочий механизм остаётся прежним — перехват HOME службой доступности; поэтому главное после каждого `adb install -r` — снова включить службу.
- **Ручная установка/обновление** (если без скрипта):
  ```powershell
  adb -s 61231HFAG1GTNX install -r apks/app-3.3.apk
  adb -s 61231HFAG1GTNX shell cmd role add-role-holder android.app.role.HOME ru.azik.mytvlauncher
  adb -s 61231HFAG1GTNX shell cmd package set-home-activity ru.azik.mytvlauncher/.MainActivity
  adb -s 61231HFAG1GTNX shell "settings put secure enabled_accessibility_services ru.azik.mytvlauncher/ru.azik.mytvlauncher.remote.RemoteInputService; settings put secure accessibility_enabled 1"
  ```
  Либо на приставке: Настройки → Приложения → Приложения по умолчанию → Домашний экран → «Мой ТВ» (на Google TV: Настройки → Система → Дом).
- **Проверено на Streamer**: виджет «Новости» — карточки Meduza («Телескоп «Нэнси Роман» прислал первые снимки…») и The Guardian с подписями «Meduza · 24 мин назад» / «The Guardian · 30 мин назад»; тап по карточке Meduza открыл `ArticleActivity` (WebView загрузил meduza.io, chromium-лог), BACK вернул на рабочий стол; после повторного включения службы доступности HOME снова открывает наш `MainActivity` (t162), FATAL нет.

## 17. Версия 3.4 — Keep-Alive: HOME без ADB (08.12.2026)

- **Симптом**: с подключённым ADB HOME открывает наш лаунчер идеально; стоит отключить ADB — Google TV (Android 14) «душит» приложение, служба доступности отваливается, HOME снова уходит в `launcherx`. Это не баг перехвата, а энергосбережение: процесс лаунчера выгружается, а вместе с ним умирает и `RemoteInputService` (роль HOME система нашему приложению не отдаёт).
- **`keepalive/KeepAliveService.kt`** (новый): foreground-сервис «Мой ТВ работает», `START_STICKY`, низкоприоритетное молчаливое уведомление (канал `keep_alive`, `IMPORTANCE_MIN`, id 771, `VISIBILITY_SECRET`), `onTaskRemoved` перезапускает себя, если лаунчер вычистили из недавних. Ничего не делает в фоне — только держит процесс. На Android 14 стартует с типом `specialUse` (манифест: `foregroundServiceType="specialUse"` + `PROPERTY_SPECIAL_USE_FGS_SUBTYPE`).
- **Запуск**: из `MainActivity.onCreate` (после `ensureAccessibilityService()`) и best-effort из `RemoteInputService.onServiceConnected`. `enabled=true` по умолчанию.
- **Манифест**: `FOREGROUND_SERVICE`, `FOREGROUND_SERVICE_SPECIAL_USE`, `POST_NOTIFICATIONS`; в `<application>` добавлен `android:persistent="true"` (best-effort: на несистемных приложениях система может игнорировать, но установку не ломает — проверено).
- **`deploy_new_box.py`**: новый шаг `[9.6/9] Энергосбережение` (после разрешений, до финального HOME):
  - `dumpsys deviceidle whitelist +ru.azik.mytvlauncher`;
  - `cmd appops set ru.azik.mytvlauncher RUN_IN_BACKGROUND allow`;
  - `cmd appops set ru.azik.mytvlauncher WAKE_LOCK allow`;
  - проверка `dumpsys deviceidle whitelist` и `appops get`, результат в отчёт (`battery_whitelisted`, `appops_run_in_background`, `appops_wake_lock`), предупреждение при неудаче;
  - `stage_permissions` дополнительно выдаёт `POST_NOTIFICATIONS`.
- **Проверено на Streamer**: `dumpsys activity services` → `isForeground=true foregroundId=771 types=0x40000000 (specialUse)`; whitelist `user,ru.azik.mytvlauncher,10119`; `RUN_IN_BACKGROUND: allow`, `WAKE_LOCK: allow`; `am kill ru.azik.mytvlauncher` процесс не убил (pid 4175 жив, сервис на месте); HOME → `ru.azik.mytvlauncher/.MainActivity`. FATAL нет.
- Версия: versionCode 76 / versionName 3.4. APK: `apks/app-3.4.apk` (MD5 F58C25C64A752BA2DA3CC880EEF830A7).
- **Ручные команды** (если без скрипта):
  ```powershell
  adb -s 61231HFAG1GTNX install -r apks/app-3.4.apk
  adb -s 61231HFAG1GTNX shell pm grant ru.azik.mytvlauncher android.permission.POST_NOTIFICATIONS
  adb -s 61231HFAG1GTNX shell dumpsys deviceidle whitelist +ru.azik.mytvlauncher
  adb -s 61231HFAG1GTNX shell cmd appops set ru.azik.mytvlauncher RUN_IN_BACKGROUND allow
  adb -s 61231HFAG1GTNX shell cmd appops set ru.azik.mytvlauncher WAKE_LOCK allow
  adb -s 61231HFAG1GTNX shell "settings put secure enabled_accessibility_services ru.azik.mytvlauncher/ru.azik.mytvlauncher.remote.RemoteInputService; settings put secure accessibility_enabled 1"
  ```

## 18. Версия 3.5 — карусель виджетов, обложки, HOME-перехват (08.12.2026)

- **Карусель**: на главном включённые виджеты показываются по одному, крупно (высота 316dp), и автоматически сменяются каждые `carousel_seconds` секунд (настройка: 5/10/15/30/Выкл, по умолчанию 10). Ручное управление: RIGHT/LEFT — остановить автосмену и переключить виджет (появляются точки-индикаторы), DOWN — войти в контент (карточки листаются RIGHT/LEFT), BACK из контента — вернуть фокус на виджет (карусель не меняется).
- **Фокус**: карусель держит невидимый «якорь» `Box(1dp, focusRequester, onPreviewKeyEvent)`, а контент виджета — не `.focusable()`, поэтому DOWN с якоря попадает в карточки, а не на плитки приложений.
- **Обложки новостей**: парсер выбирает картинку в порядке `media:content` (максимальная ширина) → `enclosure` → первое `<img>` в описании (с width ≥ 400 из атрибутов); на экран выводится только изображение шире 500px, иначе — тёмная подложка с иконкой газеты. `MediaThumb` ретраи 3×3 c (Wi-Fi Streamer просыпается позже первого кадра).
- **HOME-перехват**: в настройках тумблер «Агрессивный перехват Home (Google TV)» (`launcher_ui/aggressive_home`, по умолчанию включён). `RemoteInputService` слушает `TYPE_WINDOW_STATE_CHANGED`: если launcherx/tvlauncher получает фокус — немедленно возвращает наш лаунчер либо через `performGlobalAction(GLOBAL_ACTION_HOME)`. На китайских ТВ-боксах тумблер можно выключить — обычный HOME работает через keep-alive.
- **Проверено на Streamer**: сборка 3.5 (77) установлена; авто-смена Крипта→Витрина ТВ; RIGHT/LEFT переключают, DOWN входит в карточку новости, OK открывает `ArticleActivity` (лог `NewsWidget: open The Guardian: browser=false`), BACK возвращает фокус на карусель; 13 обложек новостей закэшированы (`files/coin-icons/news-*.png`); запуск launcherx вручную через 2 с возвращает наш лаунчер; FATAL нет.
- Версия: versionCode 77 / versionName 3.5. APK: `apks/app-3.5.apk`.


## 19. Версия 3.6 — все виджеты в карусели, 3 крупные карточки YouTube, компактные Крипта/Спорт (09.12.2026)

- **Карусель**: `MAX_WIDGETS` поднят с 3 до 12, добавлена миграция `widgets_v36_migrated`: при первом запуске 3.6 включаются все 8 виджетов (`news|weather|crypto|sport|youtube|movies_seena|movies_alpac|channels`), точки-индикаторы строятся по числу включённых. В логе `Carousel: ... size=8`.
- **DOWN в контент**: контент виджета получил собственный `FocusRequester` + `.focusable()`; если `moveFocus(Down)` с якоря не находит карточку, фокус передаётся площадке виджета и сразу пробуется первая карточка. Проверено: DOWN → ENTER на новости открывает статью.
- **Новости**: ссылки и картинки теперь абсолютизируются (`java.net.URI(base).resolve`) — RSS-относительные ссылки больше не открывают главную сайта; статья из карточки открывается в браузере/ArticleActivity по реальному URL (проверено `dat=https://meduza.io/...`). Карточки рисуются сразу с плейсхолдером (иконка газеты), фото подгружается асинхронно; «мелкие» обложки больше не скрываются.
- **YouTube**: виджет переписан на `LazyRow` из 3 крупных карточек (обложка 16:9, заголовок 2 строки 16sp, «канал · просмотры»), как в Apple TV.
- **Крипта/Спорт**: компактные карточки высотой 218dp по центру (сетка 2×3 плиток у Крипты), не растягиваются на весь экран.
- Проверено на Streamer: 3.6 (78) установлена; карусель листает все 8 виджетов; 27 обложек новостей в кэше; FATAL нет; HOME-перехват после повторного включения службы доступности работает.
- Версия: versionCode 78 / versionName 3.6. APK: `apks/app-3.6.apk` (MD5 374932DAB19F075C175C5D7CCAC01134).


## 20. Версия 3.7 — плавная карусель, яркий фокус, новый Спорт, компактная Крипта (09.12.2026)

- **Карусель без перескоков**: в `onPreviewKeyEvent` якоря игнорируется автоповтор (`nativeKeyEvent.repeatCount > 0`), KeyUp стрелок/Back съедается, LEFT/RIGHT проходят через `debounce(lastSwitchMs)` — не чаще одного переключения за 300 мс. Переход 380 мс, ease-in-out (`FastOutSlowInEasing`, slide+fade).
- **Яркий фокус внутри виджетов**: карточки новостей и YouTube — белая рамка 4 dp + свечение (`shadow` 20–22 dp белый) + масштаб 1.05; постеры фильмов — белая рамка 4 dp. Хорошо видно, что выбрано, из любого положения.
- **Спорт**: вместо бегущей строки — стеклянная карточка «Спорт сегодня» (24 sp Bold, пилюля «МСК», подпись «футбол · лыжи · биатлон»), до 6 матчей: время accent 17 sp, круглый бейдж с эмодзи ⚽/🎿/🎯, название 15 sp, лига/арена 11 sp, live-точка и счёт. Старый `Ticker` в файле остался, но не используется.
- **Крипта**: сетка 3×3 — все 9 инструментов (`VTHO/VET`, BTC, ETH, VET, ETHFI, ENA, VTHO, DOGE, XMR) видны без обрезки; плитки компактнее (иконка 14 dp, символ 10 sp, цена 13 sp, изменение 9 sp).
- Проверено на Streamer: 3.7 (79) установлена, FATAL нет, карусель листает `size=8` (лог `Carousel: key=... idx=...`), DOWN уходит в карточки. После `adb install -r` служба доступности сбрасывается — HOME-перехват возвращается после `settings put secure enabled_accessibility_services ...` (как в 3.6).
- Версия: versionCode 79 / versionName 3.7. APK: `apks/app-3.7.apk` (MD5 B152A9437DDFFB8F392A90ADD3C42E01).

## 21. Версия 3.8 — фокус с первого нажатия

**Главная правка.** `HomeScreen.kt`: DOWN теперь ставит фокус на ПЕРВУЮ карточку виджета через
`FocusRequester` (у каждого виджета свой, `firstFocus`), поэтому карточка подсвечивается сразу,
без «съеденного» первого нажатия. Пока пользователь внутри виджета, фокус удерживается
ретраем (12 × 180 мс), а BACK возвращает на карусель (`BackHandler`), а не закрывает лаунчер.
Точки-индикаторы зарезервированы по высоте и меняют только alpha — layout не прыгает и фокус
не сбрасывается.

**Виджеты.** `MediaWidgets.kt`: `NewsWidget`, `YouTubeWidget`, `MoviesWidget` (Seena/Alpac) и
`ChannelsWidget` принимают `firstFocus` и вешают `focusRequester` на первую карточку.
`CryptoWidget.kt`: не мелкий шрифт, а крупнее плитки (symbol 13sp, цена 18sp, изменение 11sp,
аватар 20dp, паддинги 12/9) — 9 монет в 3×3 читаются без обрезки. `SportsWidget.kt`: вместо
колонки — `LazyRow` карточек шириной 0.32 экрана, на экране сразу 3 события (время МСК, счёт).

**Сборки.** versionCode 80, versionName 3.8. APK: `apks/app-3.8.apk`,
MD5 `01D04212AA22DD6D94AF592AC656BF1F`, 8 818 327 Б. Установлен на Google Streamer
(сброс a11y после `install -r` — включить заново, как обычно).

## 22. Версия 3.9 — статья внутри лаунчера, фокус карусели, спортивная сетка

**Новости.** `HomeScreen.openNewsArticle` больше не полагается на `resolveActivity`/внешний
браузер: статья всегда открывается явным интентом в `ArticleActivity` (WebView) с абсолютным
`item.url`. На Google TV внешний браузер мог открывать стартовую страницу вместо статьи.

**Карусель.** LEFT/RIGHT на уровне виджетов теперь принудительно оставляют фокус на карусели
(`insideWidget = false` + `carouselFocus.requestFocus()`), поэтому при листании виджетов фокус
не «проваливается» в карточки LazyRow. Внутрь виджета фокус попадает только по DOWN.

**Спорт.** `SportsWidget` — вместо горизонтальной ленты `LazyVerticalGrid(3 колонки)`,
карточки 112 dp, на экране 6–9 событий, остальные листаются вертикально.

**Сборки.** versionCode 81, versionName 3.9. APK: `apks/app-3.9.apk`,
MD5 `D08E55D879029C88EB3CDD1857C5EB1E`, 8 509 209 Б. Установлен на Google Streamer
(после `install -r` службу доступности включить заново).

## 23. Версия 3.10 — навигация ВНУТРИ виджета

**Причина бага.** `onPreviewKeyEvent` якоря карусели вызывался и тогда, когда фокус уже был на
карточке: первое Влево/Вправо уходило в карусель (смена виджета + возврат фокуса на якорь) и
только следующее нажатие доходило до LazyRow. Плюс фоновый ретрай фокуса повторял
`requestFocus()` 12 раз за 2.2 с и перебивал навигацию.

**Исправление.**
- `onPreviewKeyEvent`: `if (insideWidget) return@onPreviewKeyEvent false` — пока фокус внутри
  виджета, стрелки идут напрямую в LazyRow, карусель их не перехватывает.
- Ретрай фокуса после DOWN останавливается на первом успешном `requestFocus()`.

**Браузер.** На Streamer установлен `com.internet.tvbrowser` (2.18.3 «Браузер»); статья
открывается явным интентом в `ArticleActivity` внутри лаунчера (по вашему варианту),
внешний браузер не участвует.

**Спорт.** Сетка 3 колонки (6–9 событий) — из 3.9, без изменений.

**Сборки.** versionCode 82, versionName 3.10. APK: `apks/app-3.10.apk`.


## 24. Версия 3.11 — стандартный фокус карусели, браузер пользователя, компактная сетка спорта (09.12.2026)

**Навигация.** Убраны все кастомные перехватчики клавиш (`onPreviewKeyEvent`) и флаг `insideWidget`.
Карусель снова живёт на стандартном Compose FocusManager: над содержимым каждого виджета —
фокусная полоска-якорь 18 dp (`focusable()`), страница виджета — обычный `Column`.
LEFT/RIGHT на якоре переключают виджеты (якоря соседних страниц), DOWN уходит в карточки,
LEFT/RIGHT внутри карточки листают только карточки, UP возвращает на якорь.
Стартовый фокус — на якоре первого виджета (до 40 повторов `requestFocus()` раз в 500 мс,
потому что после установки процесс поднимается ~10 с; KeepAliveService).

**Новости.** Клик по карточке открывает статью СТРОГО во внешнем браузере пользователя:
`Intent(ACTION_VIEW, Uri.parse(url)).setPackage("com.internet.tvbrowser")` — без `ArticleActivity`,
резолвов и фолбэков. На Streamer пакет установлен (2.18.3, «Браузер»).

**Спорт.** `SportsWidget` — `LazyVerticalGrid(columns = Fixed(2), spacing 6 dp)`, карточки 46 dp:
время/дата, команды, лига, счёт; на экране 8–10 событий, остальное листается вниз; заголовок
«Спорт · МСК / N событий». `SportsProvider.leagueLabel` принимает и еврокубки
(Champions/Europa/Conference League → Лига чемпионов/Лиги Европы/конференций), в RU_NAMES добавлены
Dortmund, Inter, PSV, Ajax, Chelsea, Hoffenheim, Man City, St-Truiden.

**Проверено на Streamer (после включения службы доступности заново).**
RIGHT/LEFT переключают виджеты (лог `Carousel: anchor id=... focused=true`), DOWN+OK в новостях
открывает `com.internet.tvbrowser/.BrowserActivity`, UP возвращает в карусель, HOME при включённой
a11y возвращает наш лаунчер.

**Ограничение источников.** FotMob сегодня отдаётся нестабильно (иначе — 403), приложение
падает на Flashscore-фиды; в снимке 09.12 были Ла Лига + зимние виды, матчи Лиги чемпионов в фиде
Flashscore на момент проверки отсутствовали. Сетка при этом показывает всё, что пришло от источника.

**Сборки.** versionCode 83, versionName 3.11. APK: `apks/app-3.11.apk`.
Установка: `adb install -r apks/app-3.11.apk`, затем заново включить службу доступности:
`adb shell "settings put secure enabled_accessibility_services ru.azik.mytvlauncher/ru.azik.mytvlauncher.remote.RemoteInputService; settings put secure accessibility_enabled 1"`.

## 25. Версия 3.12 — установщик EXE, сплит-браузер в deploy, чистка обоев (09.12.2026)

- **AndroidTV_Installer.exe** в корне проекта: нативный WinForms-инсталлятор (собран `csc`, .NET Framework 4).
  Тёмный интерфейс: список ADB-устройств и кнопка «Обновить устройства», кнопка «Установить систему», окно логов,
  прогресс. Запускает `deploy_new_box.py` найденным Python (папка `python\` рядом с EXE → PATH → типовые каталоги
  Python 3.10–3.13), передаёт `--serial`, `--apks`, `--wallpapers`, поддерживает `--dry-run`; `--selftest` пишет
  `selftest_result.json` (adb, python, список устройств).
- Исходник: `installer_src/Installer.cs`. Сборка:
  `csc /nologo /codepage:65001 /target:winexe /out:AndroidTV_Installer.exe /r:System.Windows.Forms.dll /r:System.Drawing.dll installer_src/Installer.cs`
- `tv_installer.py` — python/tkinter-версия GUI (светлая карточная вёрстка, `--selftest`, `--dry-run`) на случай,
  если .NET на машине недоступен.
- `deploy_new_box.py`:
  - обои перед заливкой принудительно чистятся (`su 0 rm -rf .../files/wallpapers/*`, fallback без su), чтобы лаунчер
    не кэшировал старые картинки;
  - сплит-браузер `com.internet.tvbrowser` (base+arch+ru+dpi из `apks/`) ставится одной командой
    `adb install-multiple -r`, обычный `adb install Browser_base.apk` падает; если нет полного набора — предупреждение.
- Кнопки Power/Reboot рисуются только при `ShellActions.hasRoot()`: на Google TV/Streamer (нет рута) скрыты,
  на Tanix/X96 (есть рут) появляются автоматически — единый APK, две сборки не нужны.
- Проверки 3.12: `AndroidTV_Installer.exe --selftest` → `selftest_result.json` с adb/python/devices; GUI открывается
  (title «AndroidTV Installer — Мой ТВ бокс»); `adb devices` видит Streamer `61231HFAG1GTNX`.

**MD5:** EXE `E700106672ADE09D020E613972528D6B` (16 384 Б).

## 26. Версия 3.13 — обои без root, фильтр APK, роль ASSISTANT после установки, бегущие заголовки YouTube (09.12.2026)

- **Обои без root (Streamer/Android 14).** `WallpaperProvider` сначала читает внутреннюю папку приложения
  `files/wallpapers`, и только если она пуста — внешнюю. `deploy_new_box.py` пишет обои через
  `run-as ru.azik.mytvlauncher`: `rm -rf files/wallpapers/*`, `adb push` в `/data/local/tmp/mytv-wallpapers/`,
  `run-as … cp /data/local/tmp/mytv-wallpapers/* files/wallpapers/`; fallback на `su` (китайские приставки).
  Проверено на Streamer: 55 обоев, `run-as` без root.
- **Фильтр APK в `apks/`.** `check_assets` читает пакет каждого APK (`Repo.read`, aapt) и оставляет только
  последнюю версию лаунчера: `_apk_version_key` берёт наибольшую версию из имени файла (`app-3.13.apk` → 313,
  `app-debug.apk` → −1), затем дату изменения. Сплит-браузер (`Browser_*`) не дедуплицируется.
  Отчёт: `apk_duplicates`; в лог — что установлено и какие версии пропущены.
- **Микрофон.** `_grant_mic`: `pm grant` + `cmd appops set … RECORD_AUDIO allow`, повтор после перезапуска
  лаунчера (Android 14 иногда применяет grant только после первого старта процесса); проверка — строка
  `RECORD_AUDIO: granted` в `dumpsys package` (голая строка в списке requested — ложный негатив).
- **HOME/ASSISTANT после установки APK.** `stage_home_final` заново включает службу доступности и возвращает
  роль `android.app.role.ASSISTANT` (`cmd role add-role-holder` + `settings put secure assistant`), иначе
  голосовая кнопка после обновления уходила в Google. Системную роль HOME Google TV не отдаёт
  (`resolve-activity` остаётся на launcherx) — экран перехватывает служба доступности; это пишется в лог
  отдельной строкой. Верхняя активность читается через `topResumedActivity`/`mResumedActivity` (`_top_activity`).
- **YouTube-виджет.** Длинный заголовок (>52 символов) едет бегущей строкой (`basicMarquee`, пауза 1.4 с),
  короткий — статично в две строки; обложки — настоящие thumbs из резолвера, фолбэк — градиент с ▶.
- **Проверки на Streamer (61231HFAG1GTNX).** Обновление 3.13 (versionCode 84): обои 55, `mic_granted=true`
  (`RECORD_AUDIO: granted=true`), роль ASSISTANT → `ru.azik.mytvlauncher`, служба доступности включена,
  лаунчер на экране (`launcher_resumed_final=true`), FATAL нет. Кнопка 84 открывает оверлей
  (`readyForSpeech`), warmup `gotAudio=true`. Голосовое распознавание дальше зависит от речи у микрофона.
- **Сборки.** versionCode 84, versionName 3.13. APK: `apks/app-3.13.apk`; установка
  `adb install -r apks/app-3.13.apk`, затем `python deploy_new_box.py` (или только шаги 9–10 скрипта).

## 27. Версия 3.14 — автозапуск после ребута на Google TV (09.12.2026)

**Проблема.** Android 14 на Streamer при загрузке стирает `enabled_accessibility_services`
(`accessibility_enabled=0`, services `null`), процесс лаунчера не стартует — остаётся стоковый
Google TV, HOME-перехват не работает.

**Решение в лаунчере:**
- `RECEIVE_BOOT_COMPLETED` + `.BootReceiver` (BOOT_COMPLETED и MY_PACKAGE_REPLACED): при загрузке
  через `Settings.Secure.putString` заново включает `enabled_accessibility_services` и
  `accessibility_enabled=1`, поднимает KeepAliveService и просит показать `MainActivity`.
- `KeepAliveService.startBootRecovery()`: FGS запускает серию повторов (12 × 5 с) — повторно
  включает a11y и выводит лаунчер, пока процесс жив.
- `WRITE_SECURE_SETTINGS` (для правки Secure settings) и `SYSTEM_ALERT_WINDOW` (обход запрета
  фонового старта Activity на Android 10+). Оба выдаются только shell-командами при деплое.
- Проверено на Streamer после реального `adb reboot`: a11y-служба восстановлена, `accessibility_enabled=1`,
  `topResumedActivity=ru.azik.mytvlauncher/.MainActivity`, HOME удерживает наш лаунчер. В logcat:
  `Background activity start ... allowed because SYSTEM_ALERT_WINDOW permission is granted`.

**Скрипт.** `stage_permissions` теперь выдаёт `WRITE_SECURE_SETTINGS` (`pm grant`) и
`SYSTEM_ALERT_WINDOW` (`appops set … allow`), пишет в отчёт `boot_secure_settings`, `overlay_allowed`,
предупреждает, если grant не прошёл.

**Отключение стокового лаунчера.** `pm disable-user com.google.android.apps.tv.launcherx` технически
проходит, но HOME после этого резолвится в `com.google.android.tungsten.setupwraith/.RecoveryActivity`
(экран восстановления Google TV) — поэтому скрипт его НЕ отключает. Аварийный возврат:
`adb shell pm enable com.google.android.apps.tv.launcherx`.

**Ручные команды (если автозапуск не сработал после ребута):**
```powershell
adb -s <serial> shell "settings put secure enabled_accessibility_services ru.azik.mytvlauncher/ru.azik.mytvlauncher.remote.RemoteInputService; settings put secure accessibility_enabled 1"
adb -s <serial> shell "am start -n ru.azik.mytvlauncher/.MainActivity"
```

**Сборки.** versionCode 85, versionName 3.14. APK: `apks/app-3.14.apk`.



## 28. Версия 3.15 — Wi-Fi после ребута и Wi-Fi ADB в инсталляторе (09.12.2026)

**Wi-Fi (скрипт).** В конец `deploy_new_box.py` добавлен шаг `stage_wifi(d)` (после
`stage_home_final`): `svc wifi disable` → пауза 2 с → `svc wifi enable`, затем
`settings put global captive_portal_mode 0`. Это лечит Google TV, который после ребута помнит
сеть, но не подключается: перезапуск Wi-Fi заставляет его поднять сохранённую сеть, а
отключение captive-portal убирает ожидание «портала». Результаты — в отчёте деплоя
(`wifi_reconnect`, `captive_portal_off`). Проверено на Streamer вручную: `captive_portal_mode=0`,
`wifi_on=1` после перезапуска.

**Инсталлятор (`AndroidTV_Installer.exe`).** `installer_src/Installer.cs` переписан (сборка
`csc /codepage:65001 /target:winexe`):
- блок **«Подключение»** сверху: индикатор **USB** (зелёный — устройство в `adb devices` без
  двоеточия) и **Wi-Fi ADB** (зелёный — серийник вида `IP:port`); опрос `adb devices` в фоне
  каждые 3 секунды;
- поля **IP-адрес**, **Порт спаривания**, **Код спаривания** и кнопка
  **«Спарить и подключиться»**: выполняет `adb pair <ip>:<port> <code>`, затем `adb connect`
  (сначала на тот же порт, затем резервно `<ip>:5555`), прогресс и результат — в логе;
- внизу прежние список устройств и кнопка **«Установить систему»** (запускает
  `deploy_new_box.py` для выбранного серийника).
- `--selftest` по-прежнему печатает JSON (`ok/root/adb/python/devices`); проверено: устройство
  `61231HFAG1GTNX`, `ok=true`, EXE 24 576 байт, MD5 `0F7DF3CCE145EB3DDD4935D8F70ECB2B`.

**Запуск.** Скопировать в папку с EXE `deploy_new_box.py`, `apks\`, `wallpapers\` (и `python\`
при необходимости) — инсталлятор ищет их рядом с собой.

## 29. Версия 3.16 — устойчивость деплоя к падениям ADB (09.12.2026)

Симптом на Streamer: на шаге 8 (назначение роли Ассистента) падал ADB-демон Windows
(`Permission denied` при записи в `Temp\adb.log`, `cannot connect to daemon`), и
`deploy_new_box.py` прерывался фатальной ошибкой.

**Сделано в `deploy_new_box.py`:**
- `Deploy.adb_cmd` повторяет упавшую команду до 3 раз; при ошибке демона
  (`cannot connect to daemon`, `failed to start daemon`, `daemon not running`,
  `daemon still not running`, `could not install *smartsocket*`, `adb server version`,
  `protocol fault`, `cannot bind`) вызывает `adb_restart_server`:
  `adb kill-server` → `adb start-server` → пауза 2 с, затем повтор.
- `pick_serial` тоже переживает падение демона (3 попытки + рестарт) и только после этого
  завершается с понятным сообщением.
- `stage_accessibility_on` больше не падает: `settings put secure enabled_accessibility_services`,
  `settings put secure assistant` и `cmd role add-role-holder ASSISTANT` выполняются через
  `sh_soft` — при сбое печатается предупреждение, скрипт идёт дальше.
- `_assign_home` / `stage_home` / `stage_home_final`: проверки HOME/a11y сделаны нефатальными.
- Wi-Fi-фикс `stage_wifi` (из 3.15) остаётся в конце деплоя.

**Проверено:** `adb kill-server`/`start-server` через новый helper возвращает устройство;
симуляция двух `cannot connect to daemon` → 3 попытки команды, 2 рестарта сервера, успех;
на Streamer повторно прогнаны `stage_accessibility_on` + `stage_home_final` — без ошибок,
роль ASSISTANT и a11y на месте, HOME остаётся за службой доступности (известное поведение
Google TV).
