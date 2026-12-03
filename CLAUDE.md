# RasspberyPiZeroVTX: внутрішня будова

Правила оформлення беруться із загального CLAUDE.md. Тут лише те, що стосується цього проєкту.

## Збірка

`python3 check.py` з кореня проєкту. Скрипт компілює всі `.py`, перевіряє тексти
на em/en dash і запускає тести з `tests/`. Код виходу 0 означає, що все пройшло.
Результатом збірки є сам вихідний код, окремих артефактів немає. На Pi проєкт лежить
у `/home/user/Desktop/VTX` (користувач `user`) і оновлюється через `git pull`, бо Pi в іншій мережі.
Шляхи в `osd-vtx.service` прописані під цей каталог. Тестам потрібні
Pillow, numpy і шрифт DejaVuSans-Bold, а залізо й pigpio не потрібні.

## Що в якому файлі

| Файл | Вміст |
|---|---|
| `osd_vtx.py` | точка входу: аргументи, config.toml, створення модулів, запуск потоків |
| `control/state.py` | `OsdState`: елементи, змінні, бажані налаштування VTX, замок, прапорець dirty |
| `control/commands.py` | `CommandProcessor`: розбір і виконання команд UART |
| `control/storage.py` | атомарний запис і читання `state.json` |
| `control/uart_server.py` | потоки прийому команд (UART, stdin) і `Responder` для відповідей |
| `video/osd_render.py` | `Osd`: фон, шрифти, малювання елементів; `ELEMENT_DEFAULTS` |
| `video/framebuffer.py` | `FrameBuffer` (запис у /dev/fb0, RGB565/24/32) і `PngSink` |
| `video/render_loop.py` | цикл перемальовування за прапорцем dirty |
| `vtx/tables.py` | банки A/B/E/F/R, перерахунок dBm у мВт |
| `vtx/links.py` | `PigpioLink` (програмний UART) і `SerialLink` (USB-UART), метод `transact` |
| `vtx/smartaudio.py` | кадри, CRC8 0xD5, парсер, драйвер `SmartAudio` |
| `vtx/tramp.py` | кадри 16 байтів, драйвер `Tramp` |
| `vtx/controller.py` | `VtxController`: черга і потік обміну, `format_status` |
| `vtx/factory.py` | `create_vtx` за секцією `[vtx]` конфігурації |
| `tests/fake_vtx.py` | емулятори SmartAudio 2.1 і Tramp з відлунням на лінії |
| `check.py` | збірка |

## Потоки й домовленості

- Головний потік крутить `run_render`. Прийом команд і обмін з VTX ідуть у фонових потоках.
- Усі зміни стану робляться під `OsdState.lock` з `dirty = True`. Малювання бере копію
  стану (`snapshot_if_needed`) і працює без замка.
- Команди VTX асинхронні: `OK VTX ...` відповідає одразу, а результат приходить подією
  `VTX ...` / `ERR VTX ...` через `Responder.send`.
- Драйвер VTX має методи `refresh`, `set_freq`, `set_power_mw`, `set_level` (індекс з 0),
  `pit`, а `refresh` повертає dict з ключами `proto, freq, ch, power_mw, pit, levels_mw`.
  Новий протокол треба робити з тим самим інтерфейсом і додати в `vtx/factory.py`.
- Відлуння на однодротовій лінії відкидають парсери протоколів, а не `links.py`.
- Новий тип елемента OSD: додати defaults у `ELEMENT_DEFAULTS`, малювання в `Osd._draw`,
  команду в `TYPE_BY_CMD` і `handlers` у `commands.py`.

## Що ще не перевірено

- Робота на реальному Pi Zero W: композитний вихід через KMS, формат /dev/fb0, pigpio.
- Обмін з реальними VTX. Особливість SmartAudio: у відповідях LEN включає CRC не в усіх
  клонах, тому парсер пробує обидва варіанти.
