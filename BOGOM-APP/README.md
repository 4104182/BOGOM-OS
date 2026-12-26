# BOGOM-APP

Hosts the Metal particle desktop on macOS.

Отображает тело из частиц на рабочем столе macOS.

## Desktop commands · Команды рабочего стола

The examples below use the source on `main`. The signed alpha archive predates these changes. A preview starts when the renderer confirms a successful build. It temporarily suspends motor learning. The five-form animation on GitHub is a design study.

Примеры относятся к исходникам в ветке `main`. В архив подписанной альфы эти изменения не входят. Временный показ начинается после подтверждения сборки. На время показа обучение движения приостановлено. Анимация на GitHub показывает задумку оформления.

| Команда | Result | Результат |
| --- | --- | --- |
| `Стань робопсом` | Switch body | Робопёс остаётся до смены тела |
| `Покажи манипулятор` | Preview for 12 seconds | Через 12 секунд возвращается прежнее тело |
| `А теперь голову робота` | Replace the preview | Показ другой формы с тем же возвратом |
| `Останься` | Keep this form | Отменить таймер |
| `Создай сосуд с широким дном, узкой талией и широким горлом` | Build a vessel from its profile | Собрать сосуд по сечениям |
| `Сделай его шире` | Resize | Изменить ширину |
| `Отмени последнее изменение` | Undo the latest edit | Вернуть предыдущую форму |
| `Вернись` | Return to the core | Вернуться к ядру |

Up to 12 edits are kept in memory for the current generated shape. Switching bodies clears this history. The three robot assemblies are procedural models for the virtual desktop.

До 12 правок текущей сборки хранятся в памяти сеанса. При смене тела история сбрасывается. Робопёс, манипулятор и голова робота собираются из геометрических деталей для виртуального рабочего стола.

[Tests · Проверки](../tests/test_desktop_forms.py)

[presence-macos/main.swift](presence-macos/main.swift) · [System](../README.md) · [По-русски](../README.ru.md) · [Contribute](../CONTRIBUTING.md)

From the repository root / Из корня проекта

```sh
python3 -I -B tools/check.py
```
