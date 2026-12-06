# Золотой образ · Tanix W2 — Zero-Touch

Один скрипт `deploy_new_box.py` превращает только что распакованную приставку
в готовый «Мой ТВ бокс»: приложения, плитки, обои, Televizo, debloat, домашний лаунчер.

---

## 1. Что должно лежать в папке

```
D:\AI\DeepSeek\mytvbox\
├─ deploy_new_box.py          ← этот скрипт
├─ HANDOFF.md                 ← инструкция
├─ apks\
│   ├─ app-debug.apk          ← наш лаунчер (2.6.0 — 3 виджета, спорт-тикер, пульт через root)
│   ├─ NoDpiTube.apk          ← YouTube
│   ├─ Seena.apk
│   ├─ Alpac.apk
│   ├─ Televizo.apk
│   ├─ Витрина ТВ.apk
│   ├─ Файловый менеджер + .apk
│   ├─ NetFix.apk             ← ставится, но НЕ настраивается
│   ├─ dddplaer.apk           ← ставится, но не на главном экране
│   └─ televizo.backup        ← бэкап Televizo (плейлист + избранное)
└─ wallpapers\                ← картинки (.jpg/.png/.webp), копируются на ТВ
```

> Если `televizo.backup` лежит в корне — тоже подойдёт: скрипт ищет его в корне и в `apks/`.

---

## 2. Подготовка приставки (5 минут, руками)

1. Подключите приставку к ТВ и к сети (Wi-Fi или Ethernet).
2. Включите отладку по USB:
   **Настройки → О системе (About) → 7 раз нажать OK на «Сборка»**
   → появится «Для разработчиков» → **Отладка по USB = Вкл**.
3. Подключите приставку к ПК **USB-кабелем** (USB-A ↔ USB-A, как для прошивки).
4. На экране ТВ появится запрос **«Разрешить отладку по USB?»** —
   поставьте галочку **«Всегда разрешать»** и нажмите **«Разрешить»**.

Проверка с ПК:

```powershell
adb devices
```

Должно быть:

```
List of devices attached
ap20116711945910e2a    device
```

Если написано `unauthorized` — повторите шаг 4 (выключите/включите отладку).

---

## 3. Запуск

```powershell
cd D:\AI\DeepSeek\mytvbox
python deploy_new_box.py
```

Полезные варианты:

```powershell
python deploy_new_box.py --dry-run          # только показать план, ничего не менять
python deploy_new_box.py --serial <serial>  # если подключено несколько устройств
python deploy_new_box.py --no-debloat       # без отключения системных пакетов
python deploy_new_box.py --skip-install     # только настройки/обои/Televizo
python deploy_new_box.py --opacity 0.5      # прозрачность виджетов 50 % (по умолчанию 35 %)
```

Время: **10–15 минут** (основное — установка Seena ~80 МБ и NoDpiTube ~45 МБ).
Перезагрузка не требуется. Все действия пишутся в `deploy_new_box.log`.

Если консоль показывает кракозябры в cmd:

```cmd
chcp 65001
python deploy_new_box.py
```

---

## 4. Что делает скрипт (9 шагов)

| # | Шаг | Результат |
|---|-----|-----------|
| 1 | Проверка устройства | модель/Android, будит экран |
| 2 | Установка APK | все 9 APK из `apks/`, `adb install -r -d` |
| 3 | Проверка пакетов | список установленного, предупреждение про SmartTube |
| 4 | Debloat | `pm disable-user` для Tanix/Oranth/Google-мусора, журнал для отката |
| 5 | Настройки лаунчера | плитки: NoDpiTube → Seena → Alpac → Televizo → Витрина → Файлы; прозрачность 35 % |
| 6 | Обои | копирование `wallpapers/*` в `files/wallpapers/` лаунчера |
| 7 | Televizo | `televizo.backup` в `files/` и `Download/`, запуск приложения |
| 8 | Служба курсора | RemoteInputService **выключена** (как в образе) |
| 9 | Домашний лаунчер | `cmd package set-home-activity ru.azik.mytvlauncher/.MainActivity` |

После запуска проверьте глазами:

- на главном экране **6 плиток**: YouTube (NoDpiTube), Seena, Alpac, Televizo, Витрина ТВ, Файлы;
- в настройках лаунчера прозрачность **35 %**;
- Wi-Fi, Bluetooth, звук, HDMI, Google-сервисы, штатные YouTube/Netflix работают;
- dddplayer и NetFix **не** на главном экране (NetFix не настроен — это нормально).

---

## 5. Если NoDpiTube не запускается сразу

Это нормально для первого запуска — приложение может требовать первичной настройки.

1. Откройте **NoDpiTube** с пульта.
2. Если чёрный экран/ошибка сети:
   - проверьте дату и время на приставке (должны быть автоматическими);
   - `Настройки Android → Приложения → NoDpiTube → Очистить данные`, запустите снова;
   - при необходимости переустановите APK вручную:
     `adb install -r -d apks\NoDpiTube.apk`.
3. Вход в аккаунт: следуйте подсказкам на экране (код на телефоне) —
   если вход не требуется, приложение работает без аккаунта.
4. Обновления NoDpiTube не ставятся автоматически — новый APK кладётся в `apks/`
   и переустанавливается тем же `adb install -r -d`.

> Голосовой поиск на новой приставке проверяйте отдельно: NoDpiTube может не
> принимать `ACTION_VIEW` с YouTube-ссылкой (тогда голос ищет только в Seena/Alpac).

---

## 6. Бэкап Televizo на Android 13/14 — рабочий способ

**Проверено на Android 14 (X96).** Внутренний пункт Televizo
«Загрузить данные приложения» на Android 14 **не работает**: у системы нет
файлового пикера (`DocumentsUI` — заглушка `Stubs$DocumentsStub`), а
`PhotoPicker` падает с `Theme.AppCompat`.

Рабочая последовательность (30 секунд руками):

1. `televizo.backup` лежит в **`/sdcard/Download/`** (скрипт уже кладёт его туда).
2. Открыть **«Файловый менеджер +»** → **Загрузки** → нажать на `televizo.backup`.
3. В диалоге «Открыть как» выбрать **«Текст»**.
4. В списке «Открыть с помощью» выбрать **Televizo**
   (первый тап только выделяет строку — нужен второй тап/OK).
5. Подтвердить **«Восстановить резервную копию?» → «Да»**.

После этого в приложении возвращаются плейлист, группы и **«Избранное»**.
Проверка: `su 0 ls -l /data/data/com.ottplay.ottplay/files/mmkv/` — файлы
`Favourites` и `mmkv.default` вырастают с 4 КБ до 65/32 КБ.

Если ФМ+ ещё не получал доступ: экран «Запрос доступа» → **«ДАЛЕЕ»** →
системный экран «Доступ ко всем файлам» → включить. Быстрее:
`adb shell cmd appops set com.alphainventor.filemanager MANAGE_EXTERNAL_STORAGE allow`.

Запасной вариант, если руками лень: добавить плейлист по ссылке
`https://raw.githubusercontent.com/azikaz808-droid/my-tv-playlist/main/playlist/my_tv_clean.m3u`
(каналы вернутся, но **«Избранное» и история — нет**).

> Старый совет «Televizo → Настройки → Восстановить» на Android 14
> бесполезен — этот путь упирается в отсутствующий файловый пикер.

---

## 7. Обои

Скрипт копирует **все** картинки из `wallpapers/` в
`/sdcard/Android/data/ru.azik.mytvlauncher/files/wallpapers/`.
Лаунчер выбирает случайную обоину при каждом возврате на главный экран.

**Важно (Android 14):** после `adb push` файлы принадлежат пользователю
`shell:shell`, а каталог имеет вид `drwxrws---` с группой `ext_data_rw`.
Приложение `ru.azik.mytvlauncher` (uid 10113) не может даже прочитать
содержимое каталога, поэтому обоев «нет». Лечение — сменить владельца:

```powershell
adb shell "su 0 chown -R 10113:10113 /sdcard/Android/data/ru.azik.mytvlauncher/files/wallpapers"
adb shell "am force-stop ru.azik.mytvlauncher"
```

Скрипт делает это автоматически (шаг 6) после копирования обоев.
Если root недоступен — обои придётся выбирать вручную.

Добавить/заменить обои без полного деплоя:

```powershell
python deploy_new_box.py --skip-install --skip-televizo --no-debloat
```

---

## 8. Откат debloat

Все отключённые пакеты записаны в `deploy_report.json` (`disabled`).
Вернуть всё назад:

```powershell
python deploy_new_box.py --restore deploy_report.json
```

Или вручную один пакет:

```powershell
adb shell pm enable com.oranth.tvlauncher
```

Удаления приложений не происходит — только `disable-user`, поэтому откат безопасен.

---

## 9. Траблшутинг

| Симптом | Что делать |
|---|---|
| `adb: no devices` | Кабель в режиме «только зарядка»? Включите отладку, подтвердите запрос на ТВ. |
| `unauthorized` | На ТВ: «Всегда разрешать» → «Разрешить». Переподключите USB. |
| `more than one device` | `--serial <serial>` (список: `adb devices`). |
| `INSTALL_FAILED_UPDATE_INCOMPATIBLE` | На ТВ удалите старую версию приложения вручную и запустите скрипт снова. |
| `run-as: package not debuggable` | В `apks/` лежит release-APK лаунчера. Замените на `app-debug.apk` (debug) — иначе плитки/прозрачность выставите вручную в настройках лаунчера. |
| HOME не переключился | `adb shell cmd package set-home-activity ru.azik.mytvlauncher/.MainActivity`, затем кнопка Home. |
| Пропал Wi-Fi/звук | Скрипт не трогает сеть/аудио. Проверьте, что не отключили лишнее: `--restore deploy_report.json`. |
| Обои не появились | Папка `wallpapers/` была пуста. Запустите шаг 7 из раздела «Обои». |

---

## 10. Что скрипт НЕ делает (намеренно)

- не включает службу доступности `RemoteInputService` (в образе она выключена);
- не настраивает NetFix (только устанавливает);
- не логинится в аккаунты Google/YouTube/Televizo;
- не ставит SmartTube (вместо него — NoDpiTube);
- не удаляет приложения — только отключает (`disable-user`).

---

## 11. Артефакты после запуска

| Файл | Что внутри |
|---|---|
| `deploy_report.json` | устройство, установленные пакеты, отключённые пакеты, предупреждения, флаги dry-run |
| `deploy_new_box.log` | полный лог шагов (UTF-8) |

Эти два файла стоит сохранить вместе с образом: по `deploy_report.json`
можно откатить debloat на конкретной приставке.

---

## 12. Что нового в 2.6.0 (лаунчер)

**Главный экран.** Три симметричных виджета одной высоты (`WidgetHeight = 336.dp`):
Погода · Крипта · Спорт. Плитки приложений уменьшены на 20% (`TileSize = 136.dp`).
Справа сверху, рядом с микрофоном, две кнопки в стиле Liquid Glass:

| Кнопка | Команда | Что делает |
|---|---|---|
| Power (красная) | `su 0 reboot -p` | выключает приставку |
| Reboot (синяя) | `su 0 reboot` | перезагружает |

Если root нет — тост «Нет root — выключение недоступно», приставка не трогается.

**Виджет «Крипта».** Одна колонка, крупный шрифт: VTHO/VET (курс), BTC, ETH, VET,
ETHFI, ENA, VTHO/USDT, DOGE/USDT, XMR/USDT. Источник — CoinGecko, обновление раз в 10 минут.

**Виджет «Погода».** Компактная сцена: солнце, объёмные тучи, заснеженные хребты,
осадки/туман анимацией. Open-Meteo, Смоленск, 7 дней, обновление раз в 10 минут.

**Виджет «Спорт».** Вертикальная бегущая строка, время строго МСК. Источник —
открытые фиды Flashscore (`local-global.flashscore.ninja`, заголовок `x-fsign: SW9D1eZo`):
футбол (РПЛ, Ла Лига, АПЛ, Эредивизи, Серия А, Бундеслига, Лига 1), Кубок/ЧМ FIS
(лыжные гонки), Кубок/ЧМ IBU (биатлон). Кэш — 10 минут, работает без ключей и регистрации.
В настройках каждый из трёх виджетов можно выключить тумблером.

**Пульт с телефона (web remote).** D-pad и OK теперь идут прямыми shell-командами
`su 0 input keyevent <код>` — работают и в чужих приложениях, а не только в лончере.
Кнопки «Пауза» и лишняя «Home» из интерфейса убраны (осталась одна Home).

**Проверка после установки:**

```bash
adb -s <serial> shell pm list packages | grep mytvlauncher
adb -s <serial> shell dumpsys package ru.azik.mytvlauncher | grep versionName   # 2.6.0
curl http://<ip-приставки>:8080/status                                          # {"ok":true,...}
```

### Как собрать 2.6.0 без Android Studio

JDK и Android SDK лежат в самой папке образа (`.toolchain\`), Gradle-кэш — в `.gradle-home\`
(обе папки в `.gitignore`, на приставку не копируются):

```powershell
$env:JAVA_HOME       = "D:\AI\DeepSeek\mytvbox\.toolchain\jdk"
$env:ANDROID_HOME    = "D:\AI\DeepSeek\mytvbox\.toolchain\sdk"
$env:GRADLE_USER_HOME = "D:\AI\DeepSeek\mytvbox\.gradle-home"
cd D:\AI\DeepSeek\mytvbox\launcher_repo
cmd /c "gradlew.bat --no-daemon --console=plain assembleDebug"
# APK: launcher_repo\app\build\outputs\apk\debug\app-debug.apk
adb -s <serial> install -r launcher_repo\app\build\outputs\apk\debug\app-debug.apk
```

`local.properties` должен указывать на локальный SDK:
`sdk.dir=D\:\\AI\\DeepSeek\\mytvbox\\.toolchain\\sdk` (сам файл в `.gitignore`).

## 13. Известное ограничение: кнопка микрофона на пульте (X96, Android 14)

Прошивка X96 отдаёт звук с пульта только системному Google-сервису. Если лаунчер держит роль ASSISTANT и открывает свой оверлей по физической кнопке, распознаватель получает тишину (проверено 2.6.15–2.6.22: задержки до 2,6 с, удержание собственного `AudioRecord` всю сессию, до 3 автоповторов, `MODE_IN_COMMUNICATION`, warm-up 200 мс). Попытка «разбудить микрофон» через `SearchActivityTrampoline` тоже не помогает: Google забирает фокус и инъекция `keyevent` до лаунчера не доходит.

Практическое решение (применено на приставке в 2.6.22):
- `su 0 pm enable com.google.android.katniss`
- `su 0 cmd role remove-role-holder android.app.role.ASSISTANT ru.azik.mytvlauncher` — роль Ассистента возвращается Google, физическая кнопка пульта открывает Google Ассистент (слышит надёжно);
- голосовой поиск лаунчера остаётся на экранной кнопке микрофона (слышит с первого раза).

Вернуть лаунчеру перехват кнопки (если понадобится):
`su 0 cmd role add-role-holder android.app.role.ASSISTANT ru.azik.mytvlauncher`
+ `settings put secure enabled_accessibility_services ru.azik.mytvlauncher/ru.azik.mytvlauncher.remote.RemoteInputService`