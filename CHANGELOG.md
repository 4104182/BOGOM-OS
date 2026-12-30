# Changelog · Изменения

## [2.1.0-alpha.3](https://github.com/BogomSPB/BOGOM-OS/releases/tag/v2.1.0-alpha.3) · 2026-12-28

Changes since the first developer alpha. Version 2.1.0-alpha.2 was an internal candidate with no public tag.

- [Compare virtual samples](CORE.md#compare-three-virtual-samples) from an empty journal. The core learns, predicts how the samples will respond to a load and checks its choice against measurements. It can defer a decision.
- BOGOM INTELLIGENCE can plan virtual trials, combine skills and review earlier predictions when conditions change.
- The [ROS 2 adapter](BOGOM-CONNECTORS/ROS2/README.md) reads joint descriptions and feedback. Physical actuation stays disabled.
- The macOS desktop supports temporary previews, shape editing, undo and motion feedback. Updated tests cover experience across restarts.

Изменения с первой открытой альфы. Версия 2.1.0-alpha.2 осталась внутренним кандидатом без публичного тега.

- [Сравнение виртуальных образцов](CORE.ru.md#сравнение-трёх-виртуальных-образцов) начинается с пустого журнала. Ядро учится, прогнозирует отклик под нагрузкой и сверяет выбор с измерениями. При недостатке данных оно может отложить решение.
- BOGOM INTELLIGENCE планирует виртуальные опыты, объединяет навыки и перепроверяет прогнозы при смене условий.
- [Адаптер ROS 2](BOGOM-CONNECTORS/ROS2/README.md) читает описание суставов и показания датчиков. Управление физическими приводами отключено.
- В оболочке macOS появились временный показ, редактирование формы, отмена и обратная связь при движении. Добавлены проверки сохранения опыта при перезапуске.

## [2.1.0-alpha.1](https://github.com/BogomSPB/BOGOM-OS/releases/tag/v2.1.0-alpha.1) · 2026-12-23

First developer source release. Offline CORE, virtual room, local learning, Text3D and macOS desktop sources.

Первый открытый выпуск исходников. Автономное ядро, виртуальная комната, локальное обучение, Text3D и оболочка macOS.
