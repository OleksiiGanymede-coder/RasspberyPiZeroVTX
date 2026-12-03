"""Пакет керування відеопередавачем (VTX) по однодротовій лінії SmartAudio або Tramp.

tables.py      частотна сітка 5,8 ГГц і перерахунок потужностей
links.py       фізичний рівень: програмний UART через pigpio або USB-UART
smartaudio.py  протокол TBS SmartAudio 1.0/2.0/2.1
tramp.py       протокол IRC Tramp
controller.py  черга команд і окремий потік обміну
factory.py     збирає все разом за секцією [vtx] з config.toml
"""
