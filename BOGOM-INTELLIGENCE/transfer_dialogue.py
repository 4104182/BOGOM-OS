# SPDX-License-Identifier: AGPL-3.0-only
"""Краткий статус для проверок совместимости. Не подключается к чату."""
from transfer_bench import BODIES,TASKS,objective
from transfer_library import active,scope


def summary(events):
    count=sum(bool(active(events,scope(objective(t),dict(name=b)))) for t in TASKS for b in BODIES)
    return f'{count} из {len(TASKS)*len(BODIES)}'
