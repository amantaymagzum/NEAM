"""Run with the same Python as NEAM; no Microsoft passwords required."""
import json
from pathlib import Path
from uuid import UUID


def main():
    path = Path(__file__).with_name('staff.json')
    print('Настройка администраторов техперсонала NEAM (от 1 до 3 пользователей).')
    print('Используйте Object ID пользователей из Microsoft Entra (не objectGUID из локального AD).')
    values = []
    try:
        count = int(input('Сколько администраторов техперсонала настроить (1-3): ').strip())
        if count not in (1, 2, 3):
            raise ValueError
    except ValueError:
        print('Нужно указать число от 1 до 3.')
        return
    for i in range(count):
        while True:
            try:
                value = str(UUID(input(f'Object ID администратора {i+1}: ').strip()))
                if value in values:
                    raise ValueError('Повторяющийся Object ID')
                values.append(value)
                break
            except ValueError:
                print('Нужен уникальный Object ID в формате UUID. Попробуйте ещё раз.')
    temporary = path.with_suffix('.json.tmp')
    temporary.write_text(json.dumps({'tech_admin_object_ids': values}, indent=2), encoding='utf-8')
    temporary.replace(path)
    print('Сохранено. Перезапустите NEAM и попросите этих пользователей выйти и войти заново.')


if __name__ == '__main__':
    main()
