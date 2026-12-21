# Разработка и автоматизация

## Однократная установка

Windows PowerShell:

~~~powershell
.\scripts\setup.ps1
~~~

macOS / Linux:

~~~bash
bash scripts/setup.sh
~~~

Скрипт создаёт .venv, устанавливает проект и dev-зависимости, затем запускает doctor.

## Ежедневный цикл

1. Обновить main и создать короткую feature-ветку.
2. Прочитать AGENTS.md и соответствующие документы.
3. Внести небольшое изменение и добавить тест.
4. Запустить scripts/check.ps1 или scripts/check.sh.
5. Проверить diff и только после этого открыть PR.

## Автоматизация в репозитории

- GitHub Actions запускает Ruff lint, форматирование, pytest и pip-audit на push/PR в main.
- Dependabot еженедельно проверяет Python-зависимости и GitHub Actions.
- pre-commit проверяет YAML, trailing whitespace, большие файлы, приватные ключи и формат Python.
- Issue templates уменьшают количество неполных баг-репортов.
- PR template напоминает о тестах, безопасности и ложных срабатываниях.

## Локальные команды

- python scripts/doctor.py — состояние окружения.
- ruff check src tests — ошибки и стиль.
- ruff check --fix src tests — безопасные автоисправления Ruff.
- ruff format src tests — автоформатирование.
- ruff format --check src tests — только проверка форматирования.
- pytest — тесты.
- pip-audit --skip-editable — поиск опубликованных уязвимостей в зависимостях окружения.
- pre-commit run --all-files — все hooks.

CI — дополнительный барьер, а не замена чтению diff и ручной проверке логики.
