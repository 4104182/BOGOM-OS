<a href="https://bogomspb.github.io/BOGOM-OS/?lang=ru">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/cover.png">
    <img width="100%" src="docs/assets/cover.gif" alt="BOGOM OS · Частицы ядра образуют робопса, манипулятор, гуманоидного робота и девушку-андроида">
  </picture>
</a>

<p align="center"><a href="https://bogomspb.github.io/BOGOM-OS/?lang=ru#experiment">Демо</a> · <a href="#первый-запуск">Запуск</a> · <a href="https://bogomspb.github.io/BOGOM-OS/?lang=ru#support">Поддержать</a> · <a href="README.md">English</a></p>

## Одно ядро. Разные тела.

**BOGOM OS** — открытая система искусственного интеллекта. Мы хотим, чтобы одно ядро могло управлять разными телами и сохранять знания при переходе из одного тела в другое.

В открытой альфе можно переключаться между виртуальными телами. Ядро заново проверяет доступные команды и хранит опыт каждого тела отдельно на устройстве. Подключение физических роботов пока в планах.

**Почему аватар поворачивает направо, а виртуальный пылесос остаётся на месте?** [Сравните шаги 4 и 7 в записи эксперимента](https://bogomspb.github.io/BOGOM-OS/?lang=ru#experiment). Команда одна и та же. У пылесоса нет доступа к комнате аватара, поэтому ядро отклоняет поворот.

## Первый запуск

[Скачайте ZIP с исходниками альфы](https://github.com/BogomSPB/BOGOM-OS/releases/download/v2.1.0-alpha.1/BOGOM-OS-2.1.0-alpha.1.zip) и [сверьте контрольную сумму](https://github.com/BogomSPB/BOGOM-OS/releases/tag/v2.1.0-alpha.1). На macOS или Linux с CPython 3.12 откройте в терминале распакованную папку `BOGOM-OS` и выполните

```sh
python3 -I -B tools/check.py
```

```text
BOGOM OS 2.1.0-alpha.1 OK 2
```

Последняя цифра показывает, сколько поворотов ядро подтвердило в виртуальной комнате. После второго поворота тело меняется, и третья команда остаётся в очереди. Проверка также восстанавливает сохранённый результат после перезапуска. Для запуска не нужны сеть и учётная запись.

[Сообщите результат в задаче № 1](https://github.com/BogomSPB/BOGOM-OS/issues/1). Достаточно указать ОС, архитектуру процессора, версию Python и последнюю строку ответа. Уберите из сообщений об ошибках имена и личные пути.

В записи на сайте третью команду дополнительно отправляют новому телу. Этот [расширенный опыт](tools/behavior) доступен в ветке `main`. ZIP содержит базовую проверку очереди.

[Руководство по CORE](CORE.ru.md) · [Что изменилось после выпуска](CHANGELOG.md)

## Участвовать

- [Предложите следующее тело](https://github.com/BogomSPB/BOGOM-OS/discussions/18). Какой сигнал ему нужен и какую команду стоит остановить при переключении?
- [Выберите первую задачу](https://github.com/BogomSPB/BOGOM-OS/contribute) или [проверьте, как ядро разделяет опыт двух тел](https://github.com/BogomSPB/BOGOM-OS/issues/20).
- [Опишите суставы и ограничения роботизированной руки для симулятора](https://github.com/BogomSPB/BOGOM-OS/issues/14).
- [Как предложить изменение](CONTRIBUTING.md). Пишите по-русски или по-английски.

## Поддержать проект

Донаты помогают оплачивать разработку BOGOM OS, доступ к API и оборудование для обучения и испытаний.

- [Lava.top · USD / EUR](https://app.lava.top/bogom)
- [CloudTips · рубли / СБП](https://pay.cloudtips.ru/p/df4be532)
- [Предложить время на GPU или оборудование](mailto:bogom@vk.com?subject=BOGOM%20OS%20%E2%80%94%20Support)

## Внутри ядра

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

Скачайте [SHA256SUMS](https://github.com/BogomSPB/BOGOM-OS/releases/download/v2.1.0-alpha.1/SHA256SUMS) в каталог с ZIP выпуска. Выполните `shasum -a 256 -c SHA256SUMS` и сравните сумму с указанной в подписанном теге.

---

**Андрей Кузнецов (Bogom)**　·　[Лицензия](LICENSE)　·　[Все задачи](https://github.com/BogomSPB/BOGOM-OS/issues)

[План](ROADMAP.md) · [Обсуждения](https://github.com/BogomSPB/BOGOM-OS/discussions/18) · [CI](https://github.com/BogomSPB/BOGOM-OS/actions/workflows/check.yml) · [AGPL-3.0-only](LICENSE)
