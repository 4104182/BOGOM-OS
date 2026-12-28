# BOGOM CORE

[BOGOM OS](../README.md)　·　[По-русски](#задача-ядра)　·　[Source](v2/local_core.py)

## The role of the core

We’re building a common way for an AI system to act through different bodies. CORE connects a task to the capabilities of the device or virtual environment that will carry it out.

- **Perception.** [ADAPT](../BOGOM-ADAPT) describes the host. [Connectors](../BOGOM-CONNECTORS) describe the body and the channels it can use to observe and act.
- **Action.** The [core](v2/local_core.py) checks the available capabilities and permissions before it dispatches a task. A command issued to one body must never run on another by accident.
- **Feedback.** CORE records the result of the operation. [MEMORY](../BOGOM-MEMORY) preserves observations in context. [INTELLIGENCE](../BOGOM-INTELLIGENCE) learns from the difference between expected and observed outcomes.

Our goal is to let the system reuse what it knows about the world while learning the specific movements and sensory signals of each body.

[Developer guide](../CORE.md)　·　[Contributing](../CONTRIBUTING.md)

## Задача ядра

Мы создаём единый способ управления разными телами. BOGOM CORE связывает задачу с возможностями устройства или виртуальной среды, где её предстоит выполнить.

- **Восприятие.** [ADAPT](../BOGOM-ADAPT) определяет ресурсы устройства. [Коннекторы](../BOGOM-CONNECTORS) сообщают, какие данные получает тело и чем оно может управлять.
- **Действие.** [Ядро](v2/local_core.py) проверяет доступность и разрешения перед выполнением задачи. Команда, предназначенная одному телу, не должна случайно уйти другому.
- **Обратная связь.** CORE фиксирует результат операции. [MEMORY](../BOGOM-MEMORY) хранит наблюдения вместе с условиями, в которых они получены. [INTELLIGENCE](../BOGOM-INTELLIGENCE) учится на расхождении между прогнозом и результатом.

Наша цель — чтобы система могла использовать общие знания о мире, осваивая движения и сигналы датчиков каждого тела отдельно.

[Руководство разработчика](../CORE.ru.md)　·　[Участие в разработке](../CONTRIBUTING.md)
