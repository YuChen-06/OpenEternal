# OpenEternal

![OpenEternal](../../docs/assets/openeternal-lockup.svg)

[English](../../README.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md) · **Português (Brasil)** · [Français](README.fr.md) · [Русский](README.ru.md)

OpenEternal é uma ferramenta para organizar e consultar registros pessoais, com armazenamento local por padrão. Ela importa notas, conversas exportadas e arquivos como evidências (`evidence`), organiza esse material em registros estruturados com referência às fontes (`claim`) e conecta os registros em um grafo. Você pode consultá-los pela linha de comando (CLI), pelo aplicativo web ou por um servidor MCP local para agentes de IA.

O OpenEternal está em fase alfa e foi pensado para uso local, por uma única pessoa. O guia rápido abaixo parte do código-fonte.

![Aplicativo web OpenEternal com dados sintéticos](../../docs/assets/openeternal-demo.png)

O banco de dados SQLite fica, por padrão, em `~/.openeternal/db/openeternal.db`, no seu dispositivo. O armazenamento local não significa que todo o processamento aconteça no dispositivo: se você configurar um provedor externo de modelos de linguagem (LLM), operações como a extração podem enviar parte dos dados a esse serviço.

## Principais recursos

- Importação de arquivos locais, texto e conversas exportadas do WeChat, com referências às evidências originais.
- Extração de registros com um modelo de linguagem, consulta de relações no grafo e análise de possíveis contradições.
- CLI, aplicativo web com FastAPI e React (em inglês e chinês) e servidor MCP local por entrada e saída padrão (STDIO).
- Verificação, backup e restauração do banco de dados.

## Início rápido

### Instalação da versão Alpha

Baixe o [wheel](https://github.com/YuChen-06/OpenEternal/releases/download/v0.2.0/openeternal-0.2.0-py3-none-any.whl) e o arquivo [SHA256SUMS](https://github.com/YuChen-06/OpenEternal/releases/download/v0.2.0/SHA256SUMS) da [prévia imutável v0.2.0 Alpha no GitHub](https://github.com/YuChen-06/OpenEternal/releases/tag/v0.2.0). No diretório de downloads, ative um ambiente virtual novo com Python 3.11 ou superior e calcule o hash do wheel.

```sh
python -m pip hash openeternal-0.2.0-py3-none-any.whl
```

Depois de conferir se o SHA-256 corresponde à entrada do wheel em `SHA256SUMS` (`cbcccdc8687734e1ca8412f67e94abeb0da76658f40e84dca2dfedddbcde891a`), instale o wheel local.

```sh
python -m pip install "./openeternal-0.2.0-py3-none-any.whl[web,mcp]"
openeternal --help
```

Para usar apenas a CLI, omita `[web,mcp]`. O extra `web` habilita o aplicativo incluído com `openeternal serve`. O extra `mcp` habilita o servidor STDIO local com `openeternal mcp serve`.

### Instalação a partir do código-fonte para desenvolvimento

Instale Python 3.11 ou superior, [uv](https://docs.astral.sh/uv/), Node.js 24 LTS (24.15.0 ou superior na série 24.x) e npm. Node.js e npm são usados para compilar a interface web. Execute os comandos na raiz de uma cópia nova do repositório, em um shell dedicado à demonstração.

```bash
cd web && npm ci && npm run build && cd ..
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

O modo de desenvolvimento dispensa a autenticação Bearer nas rotas comuns da API. Restrinja a demonstração ao endereço de loopback e use apenas dados de exemplo. O diretório temporário é removido ao sair do shell da demonstração.

Uploads e acesso a arquivos privados exigem um token Bearer válido tanto em desenvolvimento quanto em produção. O aplicativo no navegador não permite informar a chave da API. Use um cliente de API que envie o token Bearer nas rotas de arquivos em qualquer modo e em todas as rotas protegidas da API em produção.

A lista imprime um objeto JSON por linha (JSON Lines). O comando `init` inicializa apenas a estrutura do banco. Use `--demo` para adicionar dados de exemplo. A opção `--no-demo` continua disponível. Depois de iniciar o servidor, abra o [aplicativo web](http://127.0.0.1:8000) ou a [documentação da API (Swagger)](http://127.0.0.1:8000/docs). Para parar o servidor, pressione `Ctrl+C` no terminal em que ele está em execução.

Veja também as [instruções do Docker](../../README.md#docker-optional). A configuração padrão só expõe o serviço no endereço de loopback e usa um volume Docker separado. Para experimentar a interface, siga as instruções da demonstração em modo de desenvolvimento e use apenas os dados de exemplo.

## Documentação

- [Índice da documentação](../README.md) e [guia de uso](../USAGE.md)
- [Visão geral da arquitetura](../architecture/overview.md)
- [Configuração do MCP](../mcp_setup.md) e [lista de ferramentas](../mcp_tools.md)
- [Histórico de alterações](../CHANGELOG.md)
- [Guia de contribuição](../../CONTRIBUTING.md) e [licença MIT](../../LICENSE)
- [Avisos de terceiros](../../web/public/THIRD_PARTY_NOTICES.txt) sobre os componentes e recursos da interface web
