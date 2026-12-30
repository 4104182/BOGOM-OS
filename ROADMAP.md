# Roadmap · План развития

[Release 2.1.0-alpha.3](https://github.com/BogomSPB/BOGOM-OS/releases/tag/v2.1.0-alpha.3) · [Interactive replay](https://bogomspb.github.io/BOGOM-OS/#lab) · [Запись опыта](https://bogomspb.github.io/BOGOM-OS/?lang=ru#lab)

**Current question.** Can another machine reproduce both outcomes for the same three virtual samples? The core chose sample 3 for compression and deferred its choice for sideways shift. [Run both trials](CORE.md#compare-three-virtual-samples) and [report the results](https://github.com/BogomSPB/BOGOM-OS/issues/1). Hardware control remains outside this alpha.

**Ближайшая проверка.** Получатся ли на другом компьютере оба результата для тех же трёх виртуальных образцов? По сжатию ядро выбрало третий образец, по боковому сдвигу отложило решение. [Запустите оба опыта](CORE.ru.md#сравнение-трёх-виртуальных-образцов) и [сообщите результаты](https://github.com/BogomSPB/BOGOM-OS/issues/1). Управление физическими приводами в эту альфу не входит.

## Evidence and next steps · Проверки и планы

| Stage / Этап | Evidence / Проверка |
| --- | --- |
| Available / Доступно | [Offline restart](tools/check.py), [two confirmed turns and a stop](BOGOM-CONNECTORS/virtual_room.py), [restored predictions](tests/test_intelligence.py), [CORE and motion experiments · Опыты с виртуальными телами](tools/behavior) |
| Reproduce / Повторить | [Two processes, eight predictions · Два процесса, восемь прогнозов](BOGOM-INTELLIGENCE/README.md) · [Five Text3D assemblies · Пять сборок Text3D](BOGOM-INTELLIGENCE/TEXT3D.md) |
| Next / Ближайшее | [Independent runs](https://github.com/BogomSPB/BOGOM-OS/issues/1), [Text3D geometry](https://github.com/BogomSPB/BOGOM-OS/issues/2), [interrupted turns](https://github.com/BogomSPB/BOGOM-OS/issues/3) |
| Research / Исследования | [Verify separate histories across a restart / Проверить разделение опыта двух тел после перезапуска](https://github.com/BogomSPB/BOGOM-OS/issues/20) |
| Simulation / Симуляция | [Two observers](https://github.com/BogomSPB/BOGOM-OS/issues/15), [synthetic contacts](https://github.com/BogomSPB/BOGOM-OS/issues/11), [sensor mapping](https://github.com/BogomSPB/BOGOM-OS/issues/13) |
| Hardware proposal / Проектирование | [Arm fixture](https://github.com/BogomSPB/BOGOM-OS/issues/14). Document units, ranges, stale data and stop criteria in simulation before hardware review. |
| Longer term / В перспективе | Physical connectors, more flexible speech and bootable systems require separate validation. Управление приводами, свободный диалог и загрузка без установленной ОС требуют отдельных испытаний. |

## Design goals · Цели

| Goal / Цель | Next check / Следующая проверка |
|---|---|
| Hardware / Оборудование | Compare the same synthetic stream on two machines. Сравнить один поток на двух компьютерах. |
| Bodies / Тела | Switch bodies mid-command and check which actions remain valid. Проверить доступные действия при смене тела во время команды. |
| Languages / Языки | Compare the meaning of paired prompts before enabling another input language. Сверить смысл парных запросов до подключения нового языка ввода. |
| Offline / Автономность | Run a restart check without a network or a prior. Повторить проверку памяти без сети и предобученной таблицы. |

[Suggest a test / Предложить проверку](https://github.com/BogomSPB/BOGOM-OS/discussions)

## Work queue · Задачи

1. [Reproduce the alpha · Проверка запуска](https://github.com/BogomSPB/BOGOM-OS/milestone/1)
2. [Verify virtual bodies · Испытания виртуальных тел](https://github.com/BogomSPB/BOGOM-OS/milestone/2)
3. [Prepare connectors · Подготовка подключений](https://github.com/BogomSPB/BOGOM-OS/milestone/3)

[Which body should we simulate next? · Какое тело проверить следующим?](https://github.com/BogomSPB/BOGOM-OS/discussions/18)
