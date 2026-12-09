# OpenEternal

![OpenEternal](../../docs/assets/openeternal-lockup.svg)

[English](../../README.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md) · [Português (Brasil)](README.pt-BR.md) · [Français](README.fr.md) · **Русский**

OpenEternal помогает организовать личные знания и воспоминания на вашем компьютере. Он превращает заметки, файлы и экспортированные переписки в структурированные утверждения (`Claim`) со ссылками на исходные материалы (`Evidence`). Связи между утверждениями можно изучать в графе. Поиск доступен через командную строку, веб-приложение или сервер MCP для ИИ-ассистентов.

OpenEternal находится на стадии альфа-версии и рассчитан на локальное использование одним пользователем. Ниже описана сборка из исходного кода.

![Веб-приложение OpenEternal с демонстрационными данными](../../docs/assets/openeternal-demo.png)

База SQLite хранится на вашем компьютере. Если для извлечения утверждений выбран внешний поставщик моделей, ему могут передаваться необходимые для этого фрагменты исходных материалов.

## Быстрый старт

### Установка Alpha-версии

Скачайте [wheel](https://github.com/YuChen-06/OpenEternal/releases/download/v0.2.0/openeternal-0.2.0-py3-none-any.whl) и файл [SHA256SUMS](https://github.com/YuChen-06/OpenEternal/releases/download/v0.2.0/SHA256SUMS) со страницы [неизменяемого предварительного выпуска v0.2.0 Alpha на GitHub](https://github.com/YuChen-06/OpenEternal/releases/tag/v0.2.0). В каталоге загрузки активируйте новое виртуальное окружение с Python 3.11 или новее и вычислите хеш wheel.

```sh
python -m pip hash openeternal-0.2.0-py3-none-any.whl
```

Убедитесь, что SHA-256 совпадает со значением для wheel в `SHA256SUMS` (`cbcccdc8687734e1ca8412f67e94abeb0da76658f40e84dca2dfedddbcde891a`), затем установите локальный wheel.

```sh
python -m pip install "./openeternal-0.2.0-py3-none-any.whl[web,mcp]"
openeternal --help
```

Если нужна только командная строка, уберите `[web,mcp]`. Дополнение `web` позволяет запустить включённое веб-приложение командой `openeternal serve`. Дополнение `mcp` позволяет запустить локальный STDIO-сервер командой `openeternal mcp serve`.

### Установка из исходного кода для разработки

Для этого способа установки потребуются Python 3.11 или новее, `uv`, а также Node.js 24 LTS (версия 24.15 или новее в ветке 24) и npm для сборки веб-интерфейса. Выполните команды в корне новой копии репозитория в отдельной оболочке для демонстрации.

```bash
cd web
npm ci
npm run build
cd ..
uv sync --locked --extra web --extra mcp
DEMO_DIR="$(mktemp -d "$PWD/.openeternal-demo.XXXXXX")" || exit 1
trap 'rm -rf "$DEMO_DIR"' EXIT
mkdir "$DEMO_DIR/home" || exit 1
export HOME="$DEMO_DIR/home"
unset OPENETERNAL_QDRANT_PATH OPENETERNAL_LOCAL_MEDIA_CURSOR_PATH OPENETERNAL_MCP_CONFIG_PATH
export OPENETERNAL_DATA_DIR="$DEMO_DIR"
export OPENETERNAL_DB_PATH="$DEMO_DIR/db/openeternal.db"
uv run openeternal init --demo
uv run openeternal claim list --json
OPENETERNAL_ENV=development uv run openeternal serve --host 127.0.0.1
```

В режиме разработки обычные маршруты API пропускают проверку Bearer-токена. Запускайте демонстрацию только на адресе обратной петли и используйте лишь демонстрационные данные. При выходе из оболочки временный каталог удаляется.

Загрузка файлов и доступ к закрытым файлам требуют действительного Bearer-токена как в режиме разработки, так и в производственном режиме. Веб-приложение пока не поддерживает ввод ключа API. Используйте клиент, который отправляет Bearer-токен, для этих файловых маршрутов в обоих режимах и для всех защищённых маршрутов API в производственном режиме.

Список выводится в формате JSON Lines: один объект JSON на строку. Откройте [веб-приложение](http://127.0.0.1:8000) или [интерактивную документацию API](http://127.0.0.1:8000/docs). Чтобы остановить сервер, нажмите `Ctrl+C`. Чтобы инициализировать базу без демонстрационных данных, выполните `uv run openeternal init`. Только флаг `--demo` добавляет эти данные; флаг `--no-demo` по-прежнему поддерживается.

Остановив сервер, вы можете проверить демонстрационную базу в той же оболочке.

```bash
uv run openeternal claim list --json
uv run openeternal recall person --name Alice
```

## Локальные данные и MCP

По умолчанию база находится в `~/.openeternal/db/openeternal.db`. Переменная `OPENETERNAL_DATA_DIR` позволяет выбрать каталог данных внутри домашнего или текущего каталога, а `OPENETERNAL_DB_PATH` позволяет указать конкретный файл SQLite.

Чтобы использовать демонстрационные данные в Codex, Claude Code или Claude Desktop, настройте клиент по [руководству MCP](../mcp_setup.md), чтобы он запускал `openeternal mcp serve` через STDIO. Задайте для сервера те же демонстрационные пути в `OPENETERNAL_DATA_DIR` и `OPENETERNAL_DB_PATH` и оставьте оболочку демонстрации открытой на время работы. В [списке инструментов MCP](../mcp_tools.md) описано, какие операции записи требуют подтверждения.

См. также [инструкции по Docker](../../README.md#docker-optional). По умолчанию сервис доступен только на адресе обратной петли и использует отдельный том Docker. Для знакомства с интерфейсом следуйте инструкции для демонстрации в режиме разработки и используйте только демонстрационные данные.

## Документация

- [Оглавление документации](../README.md)
- [Руководство пользователя](../USAGE.md)
- [Обзор архитектуры](../architecture/overview.md)
- [История изменений](../CHANGELOG.md)

Проект распространяется по [лицензии MIT](../../LICENSE).

Сторонние веб-компоненты и ресурсы: [уведомления](../../web/public/THIRD_PARTY_NOTICES.txt).
