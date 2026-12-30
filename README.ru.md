<a href="https://bogomspb.github.io/BOGOM-OS/?lang=ru">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/cover.png">
    <img width="100%" src="docs/assets/cover.gif" alt="BOGOM OS · Частицы ядра образуют робопса, манипулятор, гуманоидного робота и девушку-андроида">
  </picture>
</a>

<p align="center"><a href="https://bogomspb.github.io/BOGOM-OS/?lang=ru#lab"><strong>Опыт</strong></a> · <a href="https://github.com/BogomSPB/BOGOM-OS/releases/download/v2.1.0-alpha.3/BOGOM-OS-2.1.0-alpha.3.zip">Скачать alpha.3</a> · <a href="#первый-запуск">Запуск</a> · <a href="https://bogomspb.github.io/BOGOM-OS/?lang=ru#support">Поддержать</a> · <a href="README.md">English</a></p>

## Одно ядро. Разные тела.

**BOGOM OS** — система ИИ с открытым исходным кодом. Ядро учится на вашем компьютере, взаимодействуя с виртуальными предметами. Мы изучаем, какие навыки ИИ может перенести из одного тела в другое и что ему нужно проверить заново.

**Три образца и три виртуальных захвата.** Ядро записывает прогноз до контрольных измерений. Меняем только вопрос и смотрим, когда данных хватает для выбора.

| Что спрашиваем | Что показал опыт в alpha.3 |
| --- | --- |
| Какой образец меньше всего сожмётся под нагрузкой? | Все три захвата подтвердили выбор **третьего образца**. |
| Какой из тех же образцов меньше всего сдвинется вбок? | Второй и третий сдвинулись почти одинаково. Ядро **отложило решение**. |

[**Сравнить прогнозы и измерения**](https://bogomspb.github.io/BOGOM-OS/?lang=ru#lab) · [Посмотреть смену тела](https://bogomspb.github.io/BOGOM-OS/?lang=ru#experiment)

Оба примера — записи симуляций. Альфа работает внутри установленной ОС. Управление физическими приводами отключено.

## Первый запуск

[**Скачать BOGOM OS 2.1.0-alpha.3.zip**](https://github.com/BogomSPB/BOGOM-OS/releases/download/v2.1.0-alpha.3/BOGOM-OS-2.1.0-alpha.3.zip) · [Выпуск и контрольные суммы](https://github.com/BogomSPB/BOGOM-OS/releases/tag/v2.1.0-alpha.3) · [Ветка разработки](https://github.com/BogomSPB/BOGOM-OS/tree/main)

На **macOS или Linux с CPython 3.12** распакуйте ZIP с номером версии и откройте в терминале папку `BOGOM-OS` с файлом `versions.json`. Для этих опытов достаточно процессора. Сеть, учётная запись и ключи API не нужны.

```sh
python3 -I -B tools/check.py
```

Ожидаемая последняя строка — `BOGOM OS 2.1.0-alpha.3 OK 2`. Ядро восстанавливает сохранённый результат после перезапуска. В виртуальной комнате оно подтверждает два поворота. Затем тело меняется, и третья команда остаётся в очереди.

**[Сообщите результат в задаче № 1](https://github.com/BogomSPB/BOGOM-OS/issues/1)**. Укажите версию выпуска, ОС, архитектуру процессора, версию Python и последнюю строку ответа. Если произошла ошибка, кратко опишите шаг. Уберите имена и личные пути.

### Какой образец сжимается меньше всего?

Задайте два вопроса по очереди. Каждый запуск начинается с пустого временного журнала и обучения с нуля. Образцы и захваты в обоих опытах одни и те же.

```sh
python3 -IB tools/compare_samples.py --count 3 --criterion compression
python3 -IB tools/compare_samples.py --count 3 --criterion shift
```

В [записи опыта](https://bogomspb.github.io/BOGOM-OS/?lang=ru#lab) первый отчёт JSON содержит `verified` и `choice = 2`. При нумерации с нуля это третий образец. Во втором отчёте — `defer`, `choice = null` и `reason = uncertain`. В конце каждого запуска ядро повторно открывает журнал, проверяет результат и удаляет временные данные.

[Руководство по CORE](CORE.ru.md) · [Данные опыта](docs/lab/alpha3.json) · [Правило выбора](https://github.com/BogomSPB/BOGOM-OS/blob/v2.1.0-alpha.3/BOGOM-INTELLIGENCE/comparison_cycle.py) · [История изменений](CHANGELOG.md)

## Исследования и сотрудничество

- **Лабораториям** — [повторить сравнение](https://github.com/BogomSPB/BOGOM-OS/issues/1) на другом компьютере и сообщить оба результата. Особенно интересны расхождения.
- **Инженерам-робототехникам** — [предложить модель манипулятора](https://github.com/BogomSPB/BOGOM-OS/issues/14) для симуляции. Пригодятся открытая спецификация, число суставов, единицы измерения и пределы движения. Оставьте приводы отключёнными.
- **Исследователям** — [проверить на вымышленных данных](https://github.com/BogomSPB/BOGOM-OS/issues/20), сохраняется ли разделение опыта двух тел после перезапуска.

## Участвовать

[Первая задача](https://github.com/BogomSPB/BOGOM-OS/contribute) · [Предложить новое тело](https://github.com/BogomSPB/BOGOM-OS/discussions/18) · [Как внести изменения](CONTRIBUTING.md)

Пишите по-русски или по-английски. Для правок кода используйте ветку `main`. Чтобы другие могли повторить опыт, указывайте тег выпуска или коммит.

## Поддержать проект

Пожертвования помогают оплачивать разработку BOGOM OS, оборудование для обучения и испытаний, а также доступ к API.

- [Lava.top · USD / EUR](https://app.lava.top/bogom) · [CloudTips · рубли / СБП](https://pay.cloudtips.ru/p/df4be532)
- [Поддержать криптовалютой](https://bogomspb.github.io/BOGOM-OS/crypto/?lang=ru) · BTC · USDT · USDC · ETH · SOL · TRX · RLUSD
- [Предложить время на GPU или оборудование](mailto:bogom@vk.com?subject=BOGOM%20OS%20-%20GPU%20or%20hardware)
- [Поддержать серию испытаний](mailto:bogom@vk.com?subject=BOGOM%20OS%20-%20Sponsor%20a%20test%20series) или [обсудить с Андреем совместный опыт](mailto:bogom@vk.com?subject=BOGOM%20OS%20-%20Gripper%20replication). Например, проверить те же образцы с новой моделью виртуального захвата.

## Внутри ядра

**Почему аватар поворачивает направо, а пылесос остаётся на месте?** [Сравните шаги 4 и 7](https://bogomspb.github.io/BOGOM-OS/?lang=ru#experiment). У пылесоса нет доступа к комнате аватара, поэтому ядро отклоняет тот же поворот. Опыт каждого тела хранится отдельно на устройстве.

[BOGOM CORE](BOGOM-CORE) проверяет, какие действия доступны текущему телу. В [BOGOM INTELLIGENCE](BOGOM-INTELLIGENCE) мы разрабатываем собственные модели. Наша цель — связать в памяти название предмета, его форму и опыт взаимодействия с ним. Например, робот мог бы узнавать знакомую чашку, а силу захвата подбирать по отклику нового манипулятора.

**[Что ядро запоминает](BOGOM-INTELLIGENCE/README.md#опыт-тела)** · Схема модулей, язык событий и проверка восьми прогнозов после перезапуска.

Для воспроизведения [опытов с движением](tools/behavior) нужны ветка `main`, macOS 14+ и Xcode Command Line Tools.

**[Настройка движения](https://bogomspb.github.io/BOGOM-OS/?lang=ru#motion)** · Контроллер оценивает отклик и инерцию суставов для заданной траектории. При действующей в каждом прогоне обратной связи после 480 кадров обучения средняя ошибка положения по всему скелету на отдельном участке снизилась в 6,8 раза у птицы и в 11,2 раза у волка. На графике показана средняя ошибка после каждого учебного блока.

[![Средняя ошибка по скелету на каждом этапе обучения](docs/assets/motor-error.png)](https://bogomspb.github.io/BOGOM-OS/?lang=ru#motion)

## Рабочий стол как виртуальное тело

![Робот с крыльями и короной, замок с тремя башнями, ракета с четырьмя стабилизаторами](docs/assets/text3d.png)

Для сборки нужны macOS 14+, Metal и Xcode Command Line Tools. В оболочке частицы образуют видимое тело ядра. Text3D строит сетку из знакомых деталей. MOTION управляет суставами поддерживаемых форм, а INTELLIGENCE сравнивает прогноз с очередным измерением. У произвольных сборных форм движения упрощены.

| В чате рабочего стола | Что происходит |
| --- | --- |
| `Стань птицей` | Частицы собираются в виртуальное тело с управляемыми крыльями. |
| `Создай робота с двумя крыльями и короной` | Text3D разбирает знакомые слова и собирает форму из деталей. |
| `Добавь две антенны` | Меняется текущая конструкция. |
| `Покажи интеллект` | Ядро показывает статистику прогнозов размера облака и нагрузки. |
| `Вернись` | На рабочий стол возвращается исходное облако частиц. |

В ветке `main` попробуйте `Стань робопсом`, затем `Покажи манипулятор`. Через 12 секунд вернётся робопёс. Команда `Останься` оставит манипулятор. [Команды оболочки](BOGOM-APP/README.md) · [Проверки](tests/test_desktop_forms.py)

[Пять команд Text3D и число деталей](BOGOM-INTELLIGENCE/TEXT3D.md)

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

Выполните из корня проекта. Приложение и тестовые сцены сохранятся во временном каталоге. Проверки используют отдельную память.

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
