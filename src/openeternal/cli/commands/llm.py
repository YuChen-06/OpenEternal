import asyncio

import typer

from openeternal.infrastructure.config import load_llm_config
from openeternal.infrastructure.llm.gateway import LLMGateway, LLMProvider
from openeternal.utils.audit import audited_command

llm_app = typer.Typer(add_completion=False)


@llm_app.command("generate")
@audited_command("llm", "generate")
def generate(prompt: str) -> None:
    """调用配置的 LLM provider 生成文本。"""
    try:
        cfg = load_llm_config()

        provider = LLMProvider(cfg.provider)
        gateway = LLMGateway(
            provider,
            base_url=cfg.base_url,
            api_key=cfg.api_key,
            model=cfg.model,
        )

        async def _run() -> None:
            resp = await gateway.generate(
                prompt,
                temperature=cfg.temperature,
                extra_body=cfg.extra_body,
            )
            typer.echo(resp.content)

        asyncio.run(_run())
    except Exception as e:
        typer.echo(f"Error: {e}", err=True)
        raise typer.Exit(code=1) from None
