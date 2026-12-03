# OSD + VTX на Raspberry Pi Zero W

Програма виводить на композитний вихід Pi Zero фон (колір або картинку) з OSD
поверх нього і керує відеопередавачем по SmartAudio або IRC Tramp. Розмітку OSD,
змінні та налаштування VTX задають текстові команди по UART від зовнішнього
контролера.

## Розпіновка

| Пін Pi Zero | Сигнал | Куди підключено |
|---|---|---|
| пад `TV` (біля `RUN`) | композитне відео | вхід відео VTX |
| 8 (GPIO14, TXD) | команди, вихід | RX контролера |
| 10 (GPIO15, RXD) | команди, вхід | TX контролера |
| 7 (GPIO4) | SmartAudio / Tramp, через резистор 1 кОм | пад керування VTX |
| 6 (GND) | земля | GND контролера і VTX, а також земля відео біля пада `TV` |

Логіка 3,3 В. Перед підключенням переміряйте, чи лінія керування VTX не тягнеться до 5 В.

На гребінці Pi Zero є лише один апаратний UART (GPIO14/15), він віддано під команди.
VTX працює через програмний UART (pigpio). Якщо замість цього підключити VTX
через USB-UART адаптер (TX адаптера через 1 кОм на лінію, RX прямо на лінію),
у `config.toml` треба поставити `link = "serial"` і вказати `serial_port`.

## Параметри інтерфейсів

| Інтерфейс | Параметри |
|---|---|
| Команди | `/dev/serial0` (PL011), 115200 бод, 8N1, рядки UTF-8 з `\n` |
| SmartAudio | 4800 бод, 8N2, half-duplex, один дріт, лінія в спокої знизу |
| Tramp | 9600 бод, 8N1, half-duplex, один дріт, кадр 16 байтів |
| Відео | PAL 720x576, 50 Гц черезрядкове (NTSC 720x480, 60 Гц) |

## Налаштування Raspberry Pi OS

Перевірялось під Raspberry Pi OS Bookworm Lite 32-bit, для інших версій шляхи можуть відрізнятись.

1. `sudo raspi-config`, далі Interface Options, Serial Port: login shell вимкнути,
   serial hardware увімкнути.
2. У `/boot/firmware/config.txt` додати:
   ```
   enable_uart=1
   dtoverlay=disable-bt
   dtoverlay=vc4-kms-v3d,composite
   ```
   `disable-bt` відключає Bluetooth і віддає повноцінний UART (PL011) на GPIO14/15.
3. У `/boot/firmware/cmdline.txt` (це один рядок) прибрати `console=serial0,115200`
   і дописати в кінець:
   ```
   video=Composite-1:720x576@50ie vt.global_cursor_default=0 consoleblank=0 logo.nologo quiet
   ```
   Для NTSC: `720x480@60ie`. Якщо картинка чорно-біла, спробуйте додати
   `vc4.tv_norm=PAL` (перевірити на вашому ядрі).
4. Вимкнути консоль на екрані і службу Bluetooth UART:
   ```
   sudo systemctl disable getty@tty1 hciuart
   ```

## Встановлення

Робочий каталог на Pi: `/home/user/Desktop/VTX` (користувач `user`). Проєкт потрапляє туди з репозиторію git,
бо Pi стоїть в іншій мережі і scp напряму недоступний.

```
sudo apt install git python3-serial python3-pil python3-numpy pigpio python3-pigpio fonts-dejavu-core
sudo systemctl enable --now pigpiod
mkdir -p ~/Desktop
git clone https://github.com/OleksiiGanymede-coder/RasspberyPiZeroVTX.git ~/Desktop/VTX
sudo usermod -aG video,dialout $USER
```

Після `usermod` перезайдіть у систему, щоб нові групи запрацювали.

Оновлення після `git push` з ПК:
```
cd ~/Desktop/VTX && git pull && python3 check.py && sudo systemctl restart osd-vtx
```

## Перевірка і запуск

Збірка (компіляція, перевірка текстів, тести, залізо не потрібне):
```
python3 check.py
```

Пробний запуск на Pi з докладним журналом:
```
python3 ~/Desktop/VTX/osd_vtx.py -v
```

Автозапуск. Служба налаштована на користувача `user` і каталог `/home/user/Desktop/VTX`; для іншого користувача виправте `User` і шляхи в `osd-vtx.service`:
```
cd ~/Desktop/VTX
sudo cp osd-vtx.service /etc/systemd/system/
sudo systemctl enable --now osd-vtx
journalctl -u osd-vtx -f
```

На ПК без Pi кадр можна намалювати у файл:
```
python3 osd_vtx.py --sim out.png --stdin --no-vtx < commands.txt
```

## Команди UART

Один рядок це одна команда. Відповідь `OK ...` або `ERR <команда> <причина>`.
Наприкінці рядка можна додати контрольну суму як у NMEA, `*HH`, де HH це XOR
усіх байтів до `*`. Без неї команда теж приймається.

### OSD

```
TXT <id> x= y= size= color= stroke= scolor= align=left|center|right show= text=...
RECT <id> x= y= w= h= color= width= fill=
IMG <id> x= y= file=
```

Повторна команда з тим самим id змінює лише передані параметри. `text=` має
стояти останнім і забирає решту рядка, `\n` у тексті переносить рядок.
Кольори задаються як `#RRGGBB`, `#RRGGBBAA` (для напівпрозорої `fill`) або назвою (`red`).
Елементи малюються в порядку створення, тобто пізніші лягають поверх ранніх.

| Команда | Дія |
|---|---|
| `BG #001020`, `BG logo.png` | фон кольором або картинкою з `images/` |
| `VAR alt 152` | змінна, у тексті підставляється як `{alt}` |
| `SHOW <id>`, `HIDE <id>` | показати або сховати елемент |
| `DEL <id>`, `CLR` | видалити один елемент або всі |
| `GET <id>`, `LIST` | параметри елемента, список id |
| `SAVE`, `LOAD` | записати або прочитати `state.json` |
| `STATUS`, `PING` | стан, перевірка зв'язку |

Вбудовані змінні: `{time}`, `{vtx_ch}`, `{vtx_freq}`, `{vtx_pwr}`, `{vtx_pit}`.

### VTX

| Команда | Дія |
|---|---|
| `VTX GET` | прочитати стан |
| `VTX CH R1` | канал, банки A, B, E, F, R |
| `VTX FREQ 5800` | довільна частота в МГц (SmartAudio 2.0+ і Tramp) |
| `VTX PWR 200` | потужність у мВт, обирається найближчий рівень |
| `VTX LVL 2` | рівень потужності за номером з 1 |
| `VTX PIT ON`, `VTX PIT OFF` | pit mode |

`OK VTX ...` означає, що команду поставлено в чергу. Після обміну з передавачем
приходить окремий рядок:
```
VTX CH=R1 FREQ=5658 PWR=25 PIT=0 PROTO=SA2.1 LEVELS=25,100,200,400
ERR VTX FREQ VTX не відповів на SmartAudio команду 4
```

### Приклад

```
RECT plate x=40 y=470 w=640 h=70 fill=#00000090 width=0
TXT vtx x=60 y=485 size=30 text={vtx_ch} {vtx_freq} МГц {vtx_pwr} {vtx_pit}
TXT alt x=60 y=120 size=34 text=Висота: {alt} м
TXT clock x=680 y=40 size=24 align=right text={time}
VAR alt 152
VTX CH R1
VTX PWR 25
SAVE
```

Кадр має 720x576, але телевізори й окуляри обрізають краї, тож важливе тримайте
приблизно на 30-40 px від країв.

## Відомі обмеження

- Програму не запускали на реальному Pi Zero з VTX. Протоколи перевірено лише на
  емуляторах у `tests/fake_vtx.py`.
- SmartAudio 2.0 повідомляє лише номер рівня потужності. Що він означає в мВт, береться
  з `sa_power_levels_mw` у `config.toml`, і цю таблицю треба звірити з вашим VTX.
- Увімкнути pit mode без перезапуску VTX можна лише в SmartAudio 2.1 і Tramp.
  У SmartAudio 2.0 команда задає стан після наступного ввімкнення, а 1.0 pit mode не має.
- Повне перемальовування кадру на Pi Zero займає порядку 100 мс, тому OSD не годиться
  для швидкої графіки на кшталт штучного горизонту.
- Якщо у вашій версії ОС немає пакета `pigpio`, керуйте VTX через USB-UART (`link = "serial"`).

## Якщо VTX не відповідає

Запустіть з `-v`: у журналі буде видно сирі байти з лінії (`rx=...`). Перевірте спільну
землю і резистор. Частина клонів SmartAudio працює на 4600-4900 бод, тоді допоможе
`baud = 4900` у секції `[vtx]`.
