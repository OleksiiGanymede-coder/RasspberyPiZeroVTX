"""Фізичний рівень однодротової лінії до VTX.

SmartAudio і Tramp працюють half-duplex по одному дроту: хост відправляє кадр,
відпускає лінію, VTX відповідає по тому самому дроту. Тому приймач завжди чує
і власну передачу (відлуння). Відкидають його парсери в smartaudio.py і tramp.py,
тут байти віддаються як є.

Обидва класи мають однаковий метод transact(), драйвери протоколів не знають,
яке залізо під ними.
"""
import time


def _collect(read, wait, done):
    """Збирає байти, доки не мине wait секунд або done(буфер) не поверне True.

    read: функція без аргументів, повертає наявні байти (може повернути b"").
    done: перевірка, чи вже прийшла повна відповідь; дозволяє не чекати весь таймаут.
    """
    buf = bytearray()
    end = time.monotonic() + wait
    while time.monotonic() < end:
        chunk = read()
        if chunk:
            buf += chunk
            if done and done(bytes(buf)):
                break
        else:
            time.sleep(0.005)  # 5 мс: на 4800 бод це приблизно 2 байти, затримка не відчутна
    return bytes(buf)


class SerialLink:
    """USB-UART або інший апаратний порт.

    Схема: TX адаптера через резистор 1 кОм на лінію VTX, RX адаптера прямо на лінію.
    Резистор обмежує струм, коли VTX і адаптер одночасно тягнуть лінію в різні боки.
    """

    def __init__(self, port, baud, stopbits):
        import serial  # імпорт тут, щоб без pyserial можна було працювати через pigpio
        # timeout 10 мс: read() не блокує надовго, цикл _collect сам рахує загальний час
        self.ser = serial.Serial(port, baud, bytesize=8, parity="N",
                                 stopbits=stopbits, timeout=0.01)

    def transact(self, data, wait, done=None):
        """Відправляє data і повертає все, що прийшло за wait секунд (разом з відлунням)."""
        self.ser.reset_input_buffer()
        self.ser.write(data)
        self.ser.flush()
        return _collect(lambda: self.ser.read(64), wait, done)

    def close(self):
        self.ser.close()


class PigpioLink:
    """Програмний half-duplex UART на будь-якому GPIO через демон pigpiod.

    Потрібен тому, що на гребінці Pi Zero є лише один апаратний UART (GPIO14/15),
    і він зайнятий каналом команд. Передача йде DMA-хвилею (wave_add_serial),
    тому таймінги точні навіть на завантаженому процесорі. Прийом через
    bb_serial_read, який семплює пін у фоні демона.
    """

    def __init__(self, gpio, baud, stopbits, pull_down):
        """gpio: BCM номер піна. pull_down: True для SmartAudio, у якого лінія в спокої знизу."""
        import pigpio
        self.pg = pigpio
        self.pi = pigpio.pi()
        if not self.pi.connected:
            raise RuntimeError("немає зв'язку з pigpiod (sudo systemctl enable --now pigpiod)")
        self.gpio = gpio
        self.baud = baud
        # pigpio задає стоп-біти в половинках біта: 2 = один стоп-біт, 4 = два
        self.stop_half = stopbits * 2
        self.pi.set_mode(gpio, pigpio.INPUT)
        self.pi.set_pull_up_down(gpio, pigpio.PUD_DOWN if pull_down else pigpio.PUD_UP)
        try:
            # якщо попередній запуск впав, читання на цьому піні могло лишитись відкритим
            self.pi.bb_serial_read_close(gpio)
        except pigpio.error:
            pass
        # приймач відкритий постійно, тому відлуння власного кадру теж потрапляє в буфер
        self.pi.bb_serial_read_open(gpio, baud, 8)

    def _read(self):
        count, data = self.pi.bb_serial_read(self.gpio)
        return bytes(data) if count > 0 else b""

    def transact(self, data, wait, done=None):
        """Відправляє data і повертає все прийняте за wait секунд (разом з відлунням)."""
        pi, pg = self.pi, self.pg
        self._read()  # викинути сміття, що назбиралось між обмінами
        pi.wave_clear()
        pi.wave_add_serial(self.gpio, self.baud, data, 0, 8, self.stop_half)
        wid = pi.wave_create()
        # спершу рівень 1 (стан спокою UART), потім вихід, щоб не дати хибний старт-біт
        pi.write(self.gpio, 1)
        pi.set_mode(self.gpio, pg.OUTPUT)
        pi.wave_send_once(wid)
        while pi.wave_tx_busy():
            time.sleep(0.001)
        pi.wave_delete(wid)
        pi.set_mode(self.gpio, pg.INPUT)  # віддаємо лінію передавачу для відповіді
        return _collect(self._read, wait, done)

    def close(self):
        try:
            self.pi.bb_serial_read_close(self.gpio)
        except self.pg.error:
            pass
        self.pi.stop()
