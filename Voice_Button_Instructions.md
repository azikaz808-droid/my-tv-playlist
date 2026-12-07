# Голосовой поиск с физической кнопки пульта · инструкция для агента

> Дополнение к HANDOFF.md («Мой ТВ бокс»). На момент составления — лаунчер **2.6.22**
> (versionCode 59); итог 2026-12-07 — **2.6.31** (versionCode 68).
> Приставка: **X96 M200A (Android 14)**, пакет лаунчера: **`ru.azik.mytvlauncher`**.
> Дата составления: 2026-12-06.
> Правило HANDOFF действует: **скриншоты ТВ не делать**, проверять только логами.
>
> **ИТОГ (2026-12-07, сборка 2.6.31 — вопрос закрыт).** Диагностика (Шаг 1) выполнена:
> вход один — `BUILTIN_MIC`, маршрут уже на нём, `setPreferredDevice` звук не возвращает.
> Дальнейшие эксперименты (2.6.26–2.6.30: режим до прогрева, свой `AudioRecord`, wake через
> `MIC`) показали, что с пульта HAL отдаёт звук только системной Google-сессии. Решение
> пользователя: **кнопка пульта → Google Ассистент**, **наш поиск → экранная кнопка**.
> План ниже оставлен как история; актуальное описание — HANDOFF 3.4 и 8.1.

---

## 1. Контекст и текущее состояние

- «Золотой образ» в `D:\AI\DeepSeek\mytvbox`, исходники лаунчера в `D:\AI\DeepSeek\mytvbox\launcher_repo`,
  сборка без Android Studio (JDK/SDK в `.toolchain\`, см. HANDOFF раздел 4.1).
- Работает: главный экран с виджетами, темы, плитки, пульт с телефона (`:8080`),
  **голос с экранной кнопки микрофона** — всегда с первого раза.
- Триггер с физической кнопки: в 2.6.15–2.6.25 он перехватывался (`voice_button.sh` +
  инъекция `KEYCODE_SEARCH`, потом intent), но звука не было; в 2.6.31 перехват убран —
  кнопка уходит системному Google Ассистенту (`RemoteInputService` → `pass through`).
  Реальное нажатие приходит как `KeyCode 231 scan=582 device=10`.
- **Текущая рабочая конфигурация на приставке (2.6.31):** `com.google.android.katniss`
  включён и держит роль ASSISTANT, физическая кнопка открывает Google Ассистент,
  наш поиск — только экранной кнопкой. Этот результат пользователь подтвердил.

## 2. Что НЕ трогать (чтобы не сломать работающую приставку)

- `com.google.android.katniss` **не отключать** — нужен для голосового тракта и физической кнопки.
- Главный экран (`HomeScreen.kt`), темы, плитки, источники виджетов (`SportsProvider`,
  `WeatherProvider`, `CryptoProvider`) — без причины не править.
- `RemoteInputService`: с 2.6.31 голосовые клавиши НЕ перехватываются — они логируются и
  уходят системе (`super.onKeyEvent`). Если вернёшь перехват, кнопка снова начнёт открывать
  наш глухой оверлей и перестанет открывать Google.
- Порядок работ HANDOFF раздел 9.4: одна правка → сборка → push → `logcat` без `FATAL` → только потом следующий шаг.
- Не повторять уже перебранное (2.6.15–2.6.30): тайминги 400–2600 мс, warm-up `AudioRecord`,
  удержание `AudioRecord` всю сессию, до 3 автоповторов, `SearchActivityTrampoline`,
  `setPreferredDevice`, `MODE_IN_COMMUNICATION` до прогрева, свой монитор входа, wake
  источником `MIC` — всё это уже проверено, звука с кнопки не даёт.

## 3. Корневая проблема (подтверждена)

Нажатие физической кнопки микрофона открывает наш оверлей «Слушаю…», но распознавание
получает тишину: `ERROR_NO_MATCH (7)` на всех попытках. С экранной кнопки всё работает.

Гипотеза (вариант 4 из HANDOFF 8.1, единственный непроверенный): при триггере кнопкой
HAL маршрутизирует вход не в `builtin_mic`, либо вход занят katniss-сессией. На прошивке
X96 звук, похоже, отдаётся только внутри собственной Google-сессии; как только микрофон
открывает стороннее приложение по кнопке — HAL отдаёт нули. Физически звук не должен
зависеть от способа триггера: если зависимость подтверждается — чинить **маршрутизацией**
(`setPreferredDevice`), а не таймингами.

**Результат проверки (2.6.23–2.6.30).** Маршрут в порядке: `routed=15/17` = `BUILTIN_MIC`,
`setPreferredDevice` результат не меняет. Матрица на экранном пути (`mode=0`) слышит речь
(MIC 20551 / VOICE_RECOGNITION 25395 / DEFAULT 21910 / CAMCORDER 7070 rms), на пути кнопки
(`mode=3`) — нули по всем источникам. Собственный `AudioRecord` (2.6.29) — `held rms=0`
все 20+ с; пробуждение источником `MIC` (2.6.30) — `nonzero=0`. Вывод: дело не в маршруте
и не в таймингах — вход с пульта активен только в системной Google-сессии.

## 4. Пошаговый план исправления

### Шаг 1. Диагностика маршрута (одна сборка 2.6.23)

**Статус: выполнен (2.6.23, лог-тег `AudioDiag`).** Матрица источников × триггеров собрана;
результат — в разделе 3 и HANDOFF 8.1. Дополнительно в 2.6.23–2.6.25 сделано полезное:
прогрев микрофона на каждый запуск (не только первый) и переход кнопки на intent вместо
инъекции.

1. Поднять `versionCode` 60 / `versionName` **2.6.23** в `app\build.gradle.kts`, скопировать APK в `..\apks\app-debug.apk`.
2. В `voice\VoiceSearchController.kt` перед `startListening` добавить:
   - лог списка input-устройств: `AudioManager.getDevices(GET_DEVICES_INPUTS)` → id/type/address/productName;
   - жёсткую привязку входа к встроенному микрофону:
     ```kotlin
     val am = getSystemService(AudioManager::class.java)
     val builtinMic = am.getDevices(AudioManager.GET_DEVICES_INPUTS)
         .firstOrNull { it.type == AudioDeviceInfo.TYPE_BUILTIN_MIC }
     val rec = AudioRecord(
         MediaRecorder.AudioSource.MIC,   // перебрать по очереди: VOICE_RECOGNITION, DEFAULT, CAMCORDER
         16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT,
         AudioRecord.getMinBufferSize(16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
     )
     builtinMic?.let { rec.preferredDevice = it }   // API 23+, minSdk 23 — доступно
     Log.d("VoiceSearch", "routed=${rec.routedDevice?.type}/${rec.routedDevice?.address}")
     // затем читать RMS ~300 мс и логировать уровни
     ```
3. Прогнать матрицу: источник `{MIC, VOICE_RECOGNITION, DEFAULT, CAMCORDER}` × триггер `{кнопка пульта, экранная кнопка}`,
   записать, где `RMS > 0`. Собрать `logcat` для каждой ячейки.

### Шаг 2. Если с привязкой `preferredDevice` звук по кнопке появился — финализация

**Статус: звук не появился, шаг не применялся.** Финализация «роль ассистента лаунчеру»
не делалась сознательно: с кнопки звук получает только Google (`katniss`), поэтому роль
оставлена ему. Проверенные промежуточные варианты (2.6.24–2.6.26): прогрев на каждый
запуск, кнопка → intent, снятие `MODE_IN_COMMUNICATION` до прогрева — на кнопке
`gotAudio=false` (однократный успех 19:17 не воспроизвёлся).

- Оставить схему: кнопка → `voice_button.sh` → инъекция `KEYCODE_SEARCH` → оверлей + привязка входа.
- Вернуть роль ассистента лаунчеру (команды в разделе 5).
- Проверить манифест `AssistantActivity`: intent-filter на `android.intent.action.ASSIST`
  и `android.intent.action.VOICE_COMMAND` с категорией `android.intent.category.DEFAULT`.

### Шаг 3. Если HAL отдаёт нули при любом сценарии «кнопка → стороннее приложение» — свой распознаватель (вариант 1 из HANDOFF)

**Статус: не понадобился (и не помог бы без звука).** Проверено в 2.6.29–2.6.30, что даже
собственный `AudioRecord` на пути кнопки получает нули, поэтому свой STT-клиент на этой
прошивке сам по себе проблему не решает.

Публичного API «скормить поток в `SpeechRecognizer`» нет — только запись и распознавание
на своей стороне. Рабочая замена на боксе — **Vosk (офлайн, русский)**:

- зависимость `com.alphacephei:vosk-android` (актуальную версию взять с Maven Central — `<УТОЧНИТЬ>` на месте);
- модель `vosk-model-small-ru` (~45 МБ) в assets, распаковка в `files/` при первом запуске;
- PCM из собственного `AudioRecord` → `Recognizer` → JSON `{"text": "..."}` →
  существующий `VoiceMenuDialog` (YouTube / Seena / Alpac);
- запасной вариант — Yandex SpeechKit (нужен ключ).

### Шаг 4. Запасной триггер (только если кнопка перестанет запускать `AssistantActivity`): ремап в keylayout

**Статус: не использовался.** Реального нажатия не хватало не из-за маппинга: кнопка
приходит как `KeyCode 231 scan=582 device=10` — это `KEYCODE_VOICE_ASSIST` (`.kl` пульта:
`key 231 CALL`, `key 217 SEARCH`). Ремап `.kl` не делался, `/vendor` не трогали.

```bash
adb shell getevent -i
# найти устройство пульта и строку "key layout file: /system/usr/keylayout/....kl"
# в этом .kl заменить "key 217 SEARCH" на свободный код (например 183, KEYCODE_PROG_RED)
# требует remount /system или /vendor в rw; перед правкой сохранить копию .kl в _audit\
```

После ремапа реальное нажатие приходит в `MainActivity.onKeyDown` / `RemoteInputService.onKeyEvent`
с новым кодом — добавить его в перехват. Самое рискованное место: делать только после
неудачи Шага 2, с копией исходного `.kl`.

## 5. Команды adb (реальные значения: пакет `ru.azik.mytvlauncher`, коды 84/217/231)

### 5.1 Подключение и состояние

```bash
adb mdns services
adb connect 192.168.1.187:5555
adb devices

adb shell dumpsys package ru.azik.mytvlauncher | grep versionName      # ожидаем 2.6.23
adb shell dumpsys accessibility | grep -m1 "Bound services"            # наша a11y-служба включена
adb shell settings get secure enabled_accessibility_services
adb shell cmd role get-role-holders android.app.role.ASSISTANT
adb shell settings get secure assistant
```

### 5.2 Установка APK

```powershell
# сборка (HANDOFF 4.1)
$env:JAVA_HOME = "D:\AI\DeepSeek\mytvbox\.toolchain\jdk"
$env:ANDROID_HOME = "D:\AI\DeepSeek\mytvbox\.toolchain\sdk"
$env:GRADLE_USER_HOME = "D:\AI\DeepSeek\mytvbox\.gradle-home"
cd D:\AI\DeepSeek\mytvbox\launcher_repo
cmd /c "gradlew.bat --no-daemon --console=plain assembleDebug"

# push по Wi-Fi (adb push больших APK рвётся — использовать нарезку)
python _audit\push_apk.py launcher_repo\app\build\outputs\apk\debug\app-debug.apk mytv_v2623
```

После установки обновление APK **сбрасывает a11y-службу** — само-починка через
`MainActivity.ensureAccessibilityService()` (лог `AccessibilityFix … fixed=true`),
либо вручную: `am force-stop ru.azik.mytvlauncher` + запуск.

### 5.3 Тест триггера кнопки (проверенные коды, итог 2.6.31)

```bash
# Физическая кнопка пульта → Google Ассистент (наш код её пропускает):
# нажать кнопку и смотреть:
adb shell logcat -d | grep -E "KeyCapture|katniss_interactor|RecognitionState"
# ожидаемо: KeyCapture: voice key 231 → system assistant (pass through)
#           katniss_interactor_VoicePlateActivity / RecognitionStateChanged : state[STARTED]

# Наш поиск — только с экранной кнопки (чип микрофона, bounds [1326,18][1422,114]):
adb shell input tap 1374 66
adb shell logcat -d | grep -E "beginVoice|mic warmup|readyForSpeech|retry after error"

# `input keyevent 231/219` до лаунчера не доходит — забирает PhoneWindowManager (так и нужно).
# `input keyevent 84` доставляется как device=-1 (можно использовать для отладки оверлея).
# Легаси-путь 2.6.15–2.6.25 (не работает как задумано, оставлен для истории):
#   adb shell am start -n ru.azik.mytvlauncher/.AssistantActivity

# лог перехвата в RemoteInputService:
adb shell logcat -d | grep -E "KeyCapture"
# ожидаемо: KeyCapture: KeyCode: 231 scan=582 device=10  (реальное нажатие)
```

### 5.4 Логика голосовой сессии (итог 2.6.31)

```bash
adb shell logcat -c
# экранная кнопка → наш поиск:
adb shell input tap 1374 66
adb shell logcat -d | grep -E "beginVoice|warmup|readyForSpeech|onResults|retry after error|audioFocus"
```

Ожидаемая цепочка (наш путь): `beginVoice remote=false` → `warmup preferredSet=true routed=15/17`
→ `mic warmup reads=.. gotAudio=true` → `audioFocus granted=true mode=3` →
`readyForSpeech in Nms` → `onResults withSpeech: true` → beep `/raw/success`.

Путь кнопки в 2.6.31 идёт мимо нас: `KeyCapture: voice key 231 → system assistant (pass through)`
→ Google `VoicePlateActivity`.

### 5.5 Диагностика аудио-HAL (Шаг 1 плана)

```bash
adb shell su 0 dumpsys media.audio_policy | grep -iA8 "input\|record"
adb shell su 0 dumpsys media.audio_flinger | grep -iA8 "input\|record thread"
```

Синтаксис root на X96: только `su 0 <cmd>`; `su -c` НЕ работает (`su: invalid uid/gid '-c'`).

### 5.6 Права и роли (итог 2.6.31: роль у Google)

```bash
# ИТОГОВОЕ состояние — роль ассистента у Google (наш APK её не трогает):
adb shell cmd role get-role-holders android.app.role.ASSISTANT
#   → com.google.android.katniss
adb shell settings get secure assistant
#   → com.google.android.katniss/.search.serviceapi.KatnissVoiceInteractionService

# Если кто-то вернул роль лаунчеру (старый сценарий Шага 2) — откатить так:
adb shell cmd role remove-role-holder android.app.role.ASSISTANT ru.azik.mytvlauncher
adb shell settings put secure assistant com.google.android.katniss/.search.serviceapi.KatnissVoiceInteractionService

# права аудио (уже должны быть в манифесте после 2.6.x — HANDOFF 5.4):
adb shell dumpsys package ru.azik.mytvlauncher | grep -E "RECORD_AUDIO|MODIFY_AUDIO_SETTINGS"
adb shell appops get ru.azik.mytvlauncher
```

Без `android.permission.MODIFY_AUDIO_SETTINGS` `setMode(MODE_IN_COMMUNICATION)` молча падает
(`AudioService: Audio Settings Permission Denial: setMode()`).

## 6. Откат

- Рабочая конфигурация «кнопка → Google Ассистент» восстанавливается так:
  ```bash
  adb shell cmd role remove-role-holder android.app.role.ASSISTANT ru.azik.mytvlauncher
  adb shell settings put secure assistant com.google.android.katniss/.search.serviceapi.KatnissVoiceInteractionService
  ```
- Архивные APK: `apks\app-debug-2.6.13.apk`, `apks\app-debug-2.5.10.apk` —
  `adb install -r` (или `python _audit\push_apk.py` по Wi-Fi).
- Если делали ремап `.kl` (Шаг 4): вернуть исходную строку `key 217 SEARCH` из копии в `_audit\`.
- Debloat-откат: `pm enable` для пакетов из `deploy_report.json`.

## 7. Чек-лист проверки на устройстве (итог 2.6.31 — всё проверено на X96 2026-12-07)

Сборка и установка:

- [x] `versionName = 2.6.31`, `versionCode = 68` в `app\build.gradle.kts`, APK скопирован в `..\apks\app-debug.apk` — сборка `assembleDebug` без ошибок.
- [x] `adb shell dumpsys package ru.azik.mytvlauncher | grep versionName` → `versionName=2.6.31`.
- [x] `logcat` после установки и запуска: `FATAL EXCEPTION` отсутствует.
- [x] `adb shell dumpsys activity activities | grep -m1 topResumedActivity` → `ru.azik.mytvlauncher/.MainActivity`.
- [x] `adb shell dumpsys accessibility | grep -m1 "Bound services"` → служба `RemoteInputService` в списке.
- [x] `curl http://<ip>:8080/status` → `{"ok":true,...}`.

Физическая кнопка (отдана Google):

- [x] Реальное нажатие кнопки микрофона на пульте → `KeyCapture: KeyCode: 231 scan=582 device=10` и `voice key 231 → system assistant (pass through)`.
- [x] Открывается Google Ассистент: `katniss_interactor_VoicePlateActivity … onLayoutChange`, `RecognitionStateChanged : state[STARTED]`.
- [x] Наш `AssistantActivity` по кнопке больше не поднимается; роль ASSISTANT у `com.google.android.katniss`.

Экранная кнопка (наш поиск):

- [x] Тап по чипу микрофона (`input tap 1374 66`) → `beginVoice remote=false` → `warmup preferredSet=true routed=15/17` → `readyForSpeech in ~1.3s`.
- [x] С речью: `mic warmup reads=.. gotAudio=true`, `onResults withSpeech: true`, beep `/raw/success` (проверено в 2.6.24 и повторно подтверждено на 2.6.31).
- [x] Маршрут входа привязан к `TYPE_BUILTIN_MIC` (id 17, `@:bottom`), он же единственный вход (`REMOTE_SUBMIX`/`TV_TUNER`/`ECHO_REFERENCE` — не микрофоны).
- [x] Пользователь подтвердил: «и с кнопки, и с экрана работает как надо» (2026-12-07).

Коммит:

- [ ] Готово к коммиту (изменения не закоммичены): `git add` явными путями в `launcher_repo`, сообщение «2.6.31: кнопка пульта → Google-ассистент, наш поиск с экрана»; после «ок» пользователя.

---

*Составлено по HANDOFF.md (разделы 3.4, 5.4, 5.5, 6, 8.1, 9) и документации Android
(KeyEvent 84/231, `AudioRecord.setPreferredDevice`, `AccessibilityService.onKeyEvent`).
Непроверенные места помечены `<УТОЧНИТЬ>` / оговоркой в тексте.*
