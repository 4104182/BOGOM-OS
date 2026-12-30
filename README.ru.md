<a href="https://bogomspb.github.io/BOGOM-OS/?lang=ru">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/cover.png">
    <img width="100%" src="docs/assets/cover.gif" alt="BOGOM OS · Ядро из частиц превращается в робопса, манипулятор, гуманоида и девушку-андроида">
  </picture>
</a>

<p align="center"><a href="https://bogomspb.github.io/BOGOM-OS/?lang=ru#lab"><strong>Эксперимент</strong></a> · <a href="https://github.com/BogomSPB/BOGOM-OS/releases/download/v2.1.0-alpha.3/BOGOM-OS-2.1.0-alpha.3.zip">Скачать alpha.3</a> · <a href="#первый-запуск">Запуск</a> · <a href="https://bogomspb.github.io/BOGOM-OS/?lang=ru#support">Поддержать</a> · <a href="README.md">English</a></p>

## Одно ядро. Разные тела.

**BOGOM OS** — система ИИ с открытым исходным кодом для роботов и виртуальных аватаров. Мы исследуем, какой опыт ядро может использовать при смене тела и что ему нужно проверить заново. В текущей альфа-версии опыты проходят в симуляции.

### Как ядро решает, достаточно ли данных

Три виртуальных захвата испытывают одни и те же три образца. Ядро прогнозирует, насколько каждый образец сожмётся и сместится вбок под нагрузкой. Затем оно сверяет прогнозы с двумя сериями измерений для каждого захвата.

| Что сравниваем | Результат в симуляции alpha.3 |
| --- | --- |
| Сжатие | **Выбран образец № 3.** Он сжался меньше остальных во всех шести проверках. |
| Боковой сдвиг | **Решение отложено.** Разница между образцами № 2 и № 3 во всех проверках меньше 0,0003 мм. Для выбора она должна превышать 0,010 мм. |

[**Сравнить прогнозы с измерениями**](https://bogomspb.github.io/BOGOM-OS/?lang=ru#lab) · [Скачать данные](docs/lab/alpha3.json) · [Изучить правило выбора](https://github.com/BogomSPB/BOGOM-OS/blob/v2.1.0-alpha.3/BOGOM-INTELLIGENCE/comparison_cycle.py)

На сайте показана запись симуляции. Эти результаты относятся к одной сцене. Перенос навыка на физического робота в этом эксперименте не проверялся.

## Первый запуск

[**Скачать BOGOM OS 2.1.0-alpha.3.zip**](https://github.com/BogomSPB/BOGOM-OS/releases/download/v2.1.0-alpha.3/BOGOM-OS-2.1.0-alpha.3.zip) · [Выпуск и контрольные суммы](https://github.com/BogomSPB/BOGOM-OS/releases/tag/v2.1.0-alpha.3) · [Ветка разработки](https://github.com/BogomSPB/BOGOM-OS/tree/main)

Альфа работает внутри установленной ОС. Управление физическими приводами отключено. Для запуска нужны **macOS или Linux и CPython 3.12**. Распакуйте архив и откройте в терминале папку `BOGOM-OS` с файлом `versions.json`. Проверки работают на процессоре без сети, учётной записи и ключей API.

```sh
python3 -I -B tools/check.py
```

Ожидаемая последняя строка — `BOGOM OS 2.1.0-alpha.3 OK 2`. Проверка охватывает перезапуск ядра и выполнение команд в виртуальной среде. Число `2` означает, что до смены устройства ядро подтвердило два поворота. Третья команда осталась в очереди.

[Сообщить результат или ошибку в задаче № 1](https://github.com/BogomSPB/BOGOM-OS/issues/1). Укажите версию BOGOM OS, операционную систему, архитектуру процессора, версию Python и последнюю строку вывода. Если запуск прервался, опишите, на каком шаге это произошло. Удалите из отчёта имена пользователей и личные пути к файлам.

### Как воспроизвести сравнение

Запустите обе команды из той же папки. Каждая команда заново обучает модель во временной папке. Состав образцов и модели захватов одинаковы в обоих запусках.

```sh
python3 -IB tools/compare_samples.py --count 3 --criterion compression
python3 -IB tools/compare_samples.py --count 3 --criterion shift
```

В первом отчёте в формате JSON ожидаются `status = verified` и `choice = 2`. Нумерация начинается с нуля, поэтому это третий образец. Во втором отчёте ожидаются `status = defer`, `choice = null` и `reason = uncertain`. Перед завершением программа повторно открывает журнал, проверяет сохранённый результат и удаляет временные данные.

[Руководство по CORE](CORE.ru.md) · [История изменений](CHANGELOG.md)

## Исследования и сотрудничество

- **Воспроизводимость.** [Повторите оба сравнения](https://github.com/BogomSPB/BOGOM-OS/issues/1) на другом компьютере. Если результаты отличаются, укажите параметры запуска и значения `status`, `choice` и `reason`.
- **Робототехника.** [Предложите модель манипулятора](https://github.com/BogomSPB/BOGOM-OS/issues/14) для симуляции. Приложите открытую спецификацию с числом суставов, единицами измерения и диапазонами движения.
- **Память.** [Предложите тест](https://github.com/BogomSPB/BOGOM-OS/issues/20), который выявит смешение истории двух виртуальных устройств после перезапуска. Используйте синтетические данные.

## Участвовать

[Первые задачи](https://github.com/BogomSPB/BOGOM-OS/contribute) · [Предложить устройство для симуляции](https://github.com/BogomSPB/BOGOM-OS/discussions/18) · [Как внести изменения](CONTRIBUTING.md)

В обсуждениях можно писать по-русски или по-английски. Готовьте изменения на основе ветки `main`. В отчётах указывайте тег выпуска или коммит.

## Поддержать проект

Пожертвования помогают оплачивать разработку открытого ядра, доступ к API и оборудование для обучения и испытаний.

[Lava.top · USD / EUR](https://app.lava.top/bogom) · [CloudTips · рубли / СБП](https://pay.cloudtips.ru/p/df4be532) · [Криптовалюта](https://bogomspb.github.io/BOGOM-OS/crypto/?lang=ru) · BTC, USDT, USDC, ETH, SOL, TRX и RLUSD

Лаборатории и компании могут [предложить совместный эксперимент](mailto:bogom@vk.com?subject=BOGOM%20OS%20-%20Gripper%20replication), [предложить оборудование или время на GPU](mailto:bogom@vk.com?subject=BOGOM%20OS%20-%20GPU%20or%20hardware) или [профинансировать серию испытаний](mailto:bogom@vk.com?subject=BOGOM%20OS%20-%20Sponsor%20a%20test%20series).

## Внутри ядра

Следующие проверки доступны в ветке `main`.

**[Смена устройства](https://bogomspb.github.io/BOGOM-OS/?lang=ru#experiment).** В контрольном запуске ядро выполняет три команды. Если после второй команды меняется виртуальное устройство, коннектор останавливает очередь. Отдельная проверка показывает, что [BOGOM CORE](BOGOM-CORE) отклоняет ту же команду при прямой отправке новому устройству.

**[Память после перезапуска](BOGOM-INTELLIGENCE/README.md#проверка-перезапуска).** Первый процесс обрабатывает 1 101 кадр синтетической последовательности и сохраняет состояние модели. Второй загружает его с диска. В [контрольном тесте](tools/learning_demo.py) совпали состояние модели и все восемь проверочных прогнозов.

**[Точность движения](https://bogomspb.github.io/BOGOM-OS/?lang=ru#motion).** После 480 кадров обучения средняя ошибка положения звеньев на отдельном участке траектории уменьшилась в 6,8 раза для модели птицы и в 11,2 раза для модели волка. Обратная связь работала во всех запусках. Для [воспроизведения](tools/behavior) нужны macOS 14 или новее и Xcode Command Line Tools.

[![Средняя ошибка положения звеньев после каждого этапа обучения](docs/assets/motor-error.png)](https://bogomspb.github.io/BOGOM-OS/?lang=ru#motion)

## Рабочий стол как виртуальное тело

Оболочка для macOS отображает виртуальную модель и позволяет менять её форму текстовыми командами. Text3D собирает геометрию из набора деталей. Для моделей с заданным скелетом MOTION управляет движением суставов. Для остальных форм доступны упрощённые движения.

[Команды оболочки](BOGOM-APP/README.md) · [Примеры геометрии](docs/assets/text3d.png) · [Проверка Text3D](BOGOM-INTELLIGENCE/TEXT3D.md) · [Тесты оболочки](tests/test_desktop_forms.py)

[14 модулей](versions.json) · [Desktop](BOGOM-APP/presence-macos) · [Text3D](BOGOM-INTELLIGENCE/gpu/text3d) · [BOGOM MOTION](BOGOM-MOTION) · [BOGOM INTELLIGENCE](BOGOM-INTELLIGENCE)

## Сборка и тесты

<details>
<summary><strong>Ядро, локальное обучение и TOUCH</strong></summary>

Для тестов локального обучения нужен компилятор C++17. NumPy требуется для дополнительной проверки числовых типов TOUCH и обработки аудиопримеров.

```sh
python3 -I -B -m unittest discover -s tests
python3 -I -B -m unittest discover -s BOGOM-TOUCH
```

</details>

<details>
<summary><strong>Рабочий стол · macOS 14+, Metal, Xcode Command Line Tools</strong></summary>

Запустите команды из корня проекта. Приложение и тестовые сцены сохранятся во временном каталоге. Для тестов создаётся отдельное хранилище.

```sh
root="$PWD"
work=$(mktemp -d)
bash BOGOM-APP/presence-macos/build.sh "$work/BOGOM.app"
cd "$work"
python3 -I -B "$root/tools/macos/test_bundle.py" "$work/BOGOM.app"
python3 -I -B "$root/tools/macos/test_shapes.py" "$work/BOGOM.app"
```

</details>

## Проверка архива

Архив `main` меняется с каждым коммитом. Для проверки подписанного выпуска выберите версию на [странице выпусков](https://github.com/BogomSPB/BOGOM-OS/releases) и скачайте приложенный к ней ZIP с номером версии и файл `SHA256SUMS`. В той же папке выполните `shasum -a 256 -c SHA256SUMS` и сверьте сумму с сообщением проверенного подписанного тега. Эта сумма относится только к ZIP данного выпуска.

---

**Андрей Кузнецов (Bogom)**　·　[Лицензия](LICENSE)　·　[Все задачи](https://github.com/BogomSPB/BOGOM-OS/issues)

[План](ROADMAP.md) · [Обсуждения](https://github.com/BogomSPB/BOGOM-OS/discussions/18) · [CI](https://github.com/BogomSPB/BOGOM-OS/actions/workflows/check.yml) · [AGPL-3.0-only](LICENSE)
