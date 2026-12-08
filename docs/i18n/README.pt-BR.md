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

Instale Python 3.11 ou superior, [uv](https://docs.astral.sh/uv/), Node.js 24 LTS (24.15.0 ou superior na série 24.x) e npm. Node.js e npm são usados para compilar a interface web. Execute os comandos na raiz de uma cópia do repositório à qual você tenha acesso. As variáveis abaixo isolam o banco de demonstração dos seus dados habituais.

```bash
cd web && npm ci && npm run build && cd ..
uv sync --locked --extra web --extra mcp

export OPENETERNAL_DATA_DIR="$PWD/.openeternal/demo"
export OPENETERNAL_DB_PATH="$OPENETERNAL_DATA_DIR/db/openeternal.db"
uv run openeternal init --demo
uv run openeternal claim list --json
OPENETERNAL_ENV=development uv run openeternal serve --host 127.0.0.1
```

O último comando desativa a autenticação apenas para esta demonstração. Mantenha o acesso local e use apenas os dados de exemplo.

O cliente do navegador ainda não tem um fluxo para informar a chave da API. Com a autenticação habilitada, uploads e visualizações de anexos privados exigem um cliente de API que envie um token Bearer.

A lista imprime um objeto JSON por linha (JSON Lines). O comando `init` inicializa apenas a estrutura do banco. Use `--demo` para adicionar dados de exemplo. A opção `--no-demo` continua disponível. Depois de iniciar o servidor, abra o [aplicativo web](http://127.0.0.1:8000) ou a [documentação da API (Swagger)](http://127.0.0.1:8000/docs). Para parar o servidor, pressione `Ctrl+C` no terminal em que ele está em execução.

Veja também as [instruções do Docker](../../README.md#docker-optional). A configuração padrão só expõe o serviço no endereço local e usa um volume Docker separado. Para experimentar a interface, siga as instruções da demonstração sem autenticação e use apenas os dados de exemplo.

## Documentação

- [Índice da documentação](../README.md) e [guia de uso](../USAGE.md)
- [Visão geral da arquitetura](../architecture/overview.md)
- [Configuração do MCP](../mcp_setup.md) e [lista de ferramentas](../mcp_tools.md)
- [Histórico de alterações](../CHANGELOG.md)
- [Guia de contribuição](../../CONTRIBUTING.md) e [licença MIT](../../LICENSE)
- [Avisos de terceiros](../../web/public/THIRD_PARTY_NOTICES.txt) sobre os componentes e recursos da interface web
